"""
sync_tpv_to_garmin.py
=====================
Importa atividades novas do Training Peaks Virtual para o Garmin Connect.

Uso:
    uv run --directory mcp/garmin_mcp python ../../sync_tpv_to_garmin.py
    uv run --directory mcp/garmin_mcp python ../../sync_tpv_to_garmin.py --dry-run
    uv run --directory mcp/garmin_mcp python ../../sync_tpv_to_garmin.py --folder "C:\\outro\\caminho"

Controle de estado:
    tpv_sync_state.json — criado na mesma pasta deste script.
    Armazena a lista de arquivos já enviados, a data/hora do último envio
    e o ID da última atividade criada no Garmin.
"""

import argparse
import json
import os
import sys
import io
from datetime import datetime, timezone
from pathlib import Path
from dotenv import load_dotenv

# Carrega variáveis do arquivo .env (se existir) sem sobrescrever variáveis já definidas no ambiente
load_dotenv(Path(__file__).parent / ".env")

# ---------------------------------------------------------------------------
# Configuração
# ---------------------------------------------------------------------------
# Defina TPV_FIT_FOLDER no arquivo .env ou passe --folder na linha de comando.
DEFAULT_FOLDER = os.getenv("TPV_FIT_FOLDER", "")
STATE_FILE = Path(__file__).parent / "tpv_sync_state.json"
TOKENSTORE = os.getenv("GARMINTOKENS") or os.path.expanduser("~/.garminconnect")


# ---------------------------------------------------------------------------
# Estado persistente
# ---------------------------------------------------------------------------
def load_state() -> dict:
    if STATE_FILE.exists():
        with STATE_FILE.open("r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "uploaded_files": [],
        "last_sync": None,
        "last_activity_id": None,
    }


def save_state(state: dict) -> None:
    with STATE_FILE.open("w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
    print(f"  Estado salvo em: {STATE_FILE}")


# ---------------------------------------------------------------------------
# Autenticação
# ---------------------------------------------------------------------------
def init_garmin():
    from garminconnect import (
        Garmin,
        GarminConnectAuthenticationError,
        GarminConnectConnectionError,
        GarminConnectTooManyRequestsError,
    )

    # Silencia erros de validação de token da biblioteca
    old_stderr = sys.stderr
    sys.stderr = io.StringIO()
    try:
        client = Garmin()
        client.login(TOKENSTORE)
    except Exception as e:
        sys.stderr = old_stderr
        print(f"\nERRO: Não foi possível autenticar: {e}")
        print(
            "\nVocê precisa autenticar primeiro. Execute:\n"
            "  cd mcp/garmin_mcp\n"
            "  uv run python -c \""
            "from garmin_mcp.auth_cli import main; main()\"\n"
            "Ou use o auth_cli diretamente:\n"
            "  uv run python -m garmin_mcp.auth_cli\n"
        )
        sys.exit(1)
    finally:
        sys.stderr = old_stderr

    return client


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def list_fit_files(folder: str) -> list[str]:
    """Retorna lista de arquivos .fit ordenados por nome (= ordem cronológica)."""
    p = Path(folder)
    if not p.is_dir():
        print(f"ERRO: Pasta não encontrada: {folder}")
        sys.exit(1)
    files = sorted(f.name for f in p.iterdir() if f.suffix.lower() == ".fit")
    return files


def filename_to_datetime(name: str) -> str:
    """Extrai data/hora legível do padrão <id>_YYYYMMDD_HHMMSS_c.fit."""
    import re
    m = re.search(r"_(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})_", name)
    if m:
        return f"{m[1]}-{m[2]}-{m[3]} {m[4]}:{m[5]}:{m[6]}"
    return name


# ---------------------------------------------------------------------------
# Importação
# ---------------------------------------------------------------------------
def _extract_activity_id(response) -> int | None:
    """Extrai o internalId da resposta de upload do Garmin.

    A biblioteca garminconnect pode retornar:
    - dict com 'detailedImportResult'
    - objeto requests.Response (quando api=True não faz parse automático)
    - None
    """
    if response is None:
        return None
    # Tenta extrair JSON de um objeto Response
    if hasattr(response, "json"):
        try:
            response = response.json()
        except Exception:
            return None
    if not isinstance(response, dict):
        return None
    # Estrutura padrão do Garmin Connect upload
    successes = (
        response.get("detailedImportResult", {}).get("successes") or []
    )
    if successes:
        return successes[0].get("internalId")
    return None


def upload_file(client, full_path: str) -> dict:
    """Faz upload de um arquivo FIT. Retorna dict com status e detalhes."""
    filename = os.path.basename(full_path)
    try:
        response = client.upload_activity(full_path)
        activity_id = _extract_activity_id(response)
        return {"status": "success", "file": filename, "activity_id": activity_id}
    except Exception as e:
        err = str(e)
        if "409" in err or "duplicate" in err.lower() or "already" in err.lower():
            return {"status": "skipped", "file": filename, "reason": "já enviada"}
        return {"status": "error", "file": filename, "message": err}


def run_sync(folder: str, dry_run: bool = False) -> None:
    state = load_state()
    already_uploaded: set = set(state.get("uploaded_files", []))

    all_files = list_fit_files(folder)
    new_files = [f for f in all_files if f not in already_uploaded]

    print(f"\n{'='*60}")
    print(f"Training Peaks Virtual → Garmin Connect")
    print(f"{'='*60}")
    print(f"Pasta  : {folder}")
    print(f"Estado : {STATE_FILE}")
    print(f"Total  : {len(all_files)} arquivos  |  Novos: {len(new_files)}  |  Já enviados: {len(already_uploaded)}")

    if not new_files:
        print("\nNenhuma atividade nova para importar.")
        return

    print(f"\nArquivos a importar ({len(new_files)}):")
    for f in new_files:
        print(f"  {filename_to_datetime(f)}  {f}")

    if dry_run:
        print("\n[DRY RUN] Nenhum arquivo foi enviado.")
        return

    print("\nIniciando upload...\n")

    client = init_garmin()

    results = {"success": [], "skipped": [], "error": []}
    last_activity_id = state.get("last_activity_id")

    for filename in new_files:
        full_path = os.path.join(folder, filename)
        dt = filename_to_datetime(filename)
        print(f"  [{dt}] {filename} ... ", end="", flush=True)

        result = upload_file(client, full_path)
        status = result["status"]
        results[status].append(result)

        if status == "success":
            already_uploaded.add(filename)
            if result.get("activity_id"):
                last_activity_id = result["activity_id"]
            print(f"OK  (activity_id={result.get('activity_id')})")
        elif status == "skipped":
            already_uploaded.add(filename)  # marcar como processado
            print(f"JÁ ENVIADA")
        else:
            print(f"ERRO: {result.get('message')}")

    # Salva estado atualizado
    state["uploaded_files"] = sorted(already_uploaded)
    state["last_sync"] = datetime.now(timezone.utc).isoformat()
    state["last_activity_id"] = last_activity_id
    save_state(state)

    # Relatório final
    print(f"\n{'='*60}")
    print(f"Resultado:")
    print(f"  ✓ Enviadas  : {len(results['success'])}")
    print(f"  ~ Ignoradas : {len(results['skipped'])} (já existiam)")
    print(f"  ✗ Erros     : {len(results['error'])}")

    if results["error"]:
        print("\nErros detalhados:")
        for r in results["error"]:
            print(f"  {r['file']}: {r['message']}")

    print(f"{'='*60}\n")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="Sincroniza atividades do Training Peaks Virtual para o Garmin Connect"
    )
    parser.add_argument(
        "--folder",
        default=None,
        help=(
            "Caminho da pasta com arquivos .fit. "
            "Se omitido, usa a variável de ambiente TPV_FIT_FOLDER."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Lista os arquivos a enviar sem fazer upload",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Limpa o estado e reenvia todas as atividades",
    )
    args = parser.parse_args()

    if args.reset:
        if STATE_FILE.exists():
            STATE_FILE.unlink()
            print(f"Estado resetado: {STATE_FILE}")

    folder = args.folder or DEFAULT_FOLDER
    if not folder:
        print(
            "ERRO: Pasta de arquivos FIT não configurada.\n"
            "Defina a variável de ambiente TPV_FIT_FOLDER ou use --folder:\n"
            '  $env:TPV_FIT_FOLDER = "C:\\Users\\<usuario>\\<pasta_fit>"\n'
            "  python sync_tpv_to_garmin.py --folder \"C:\\caminho\\para\\FITFiles\""
        )
        sys.exit(1)

    run_sync(folder=folder, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
