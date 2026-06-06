"""
Data management functions for Garmin Connect MCP Server
"""
import json
import os
import datetime
from typing import Any, Dict, List, Optional, Union

# The garmin_client will be set by the main file
garmin_client = None


def configure(client):
    """Configure the module with the Garmin client instance"""
    global garmin_client
    garmin_client = client


def register_tools(app):
    """Register all data management tools with the MCP server app"""
    
    @app.tool()
    async def add_body_composition(
        date: str,
        weight: float,
        percent_fat: Optional[float] = None,
        percent_hydration: Optional[float] = None,
        visceral_fat_mass: Optional[float] = None,
        bone_mass: Optional[float] = None,
        muscle_mass: Optional[float] = None,
        basal_met: Optional[float] = None,
        active_met: Optional[float] = None,
        physique_rating: Optional[int] = None,
        metabolic_age: Optional[float] = None,
        visceral_fat_rating: Optional[int] = None,
        bmi: Optional[float] = None
    ) -> str:
        """Add body composition data
        
        Args:
            date: Date in YYYY-MM-DD format
            weight: Weight in kg
            percent_fat: Body fat percentage
            percent_hydration: Hydration percentage
            visceral_fat_mass: Visceral fat mass
            bone_mass: Bone mass
            muscle_mass: Muscle mass
            basal_met: Basal metabolic rate
            active_met: Active metabolic rate
            physique_rating: Physique rating
            metabolic_age: Metabolic age
            visceral_fat_rating: Visceral fat rating
            bmi: Body Mass Index
        """
        try:
            result = garmin_client.add_body_composition(
                date,
                weight=weight,
                percent_fat=percent_fat,
                percent_hydration=percent_hydration,
                visceral_fat_mass=visceral_fat_mass,
                bone_mass=bone_mass,
                muscle_mass=muscle_mass,
                basal_met=basal_met,
                active_met=active_met,
                physique_rating=physique_rating,
                metabolic_age=metabolic_age,
                visceral_fat_rating=visceral_fat_rating,
                bmi=bmi
            )
            return json.dumps(result, indent=2)
        except Exception as e:
            return f"Error adding body composition data: {str(e)}"
    
    @app.tool()
    async def set_blood_pressure(
        systolic: int,
        diastolic: int,
        pulse: int,
        notes: Optional[str] = None
    ) -> str:
        """Set blood pressure values
        
        Args:
            systolic: Systolic pressure (top number)
            diastolic: Diastolic pressure (bottom number)
            pulse: Pulse rate
            notes: Optional notes
        """
        try:
            result = garmin_client.set_blood_pressure(
                systolic, diastolic, pulse, notes=notes
            )
            return json.dumps(result, indent=2)
        except Exception as e:
            return f"Error setting blood pressure values: {str(e)}"
    
    @app.tool()
    async def add_hydration_data(
        value_in_ml: int,
        cdate: str,
        timestamp: str
    ) -> str:
        """Add hydration data
        
        Args:
            value_in_ml: Amount of liquid in milliliters
            cdate: Date in YYYY-MM-DD format
            timestamp: Timestamp in YYYY-MM-DDThh:mm:ss.sss format
        """
        try:
            result = garmin_client.add_hydration_data(
                value_in_ml=value_in_ml,
                cdate=cdate,
                timestamp=timestamp
            )
            return json.dumps(result, indent=2)
        except Exception as e:
            return f"Error adding hydration data: {str(e)}"

    @app.tool()
    async def upload_activity_file(file_path: str) -> str:
        """Upload a single activity file (FIT, GPX or TCX) to Garmin Connect.

        Args:
            file_path: Absolute path to the activity file (.fit, .gpx or .tcx)
        """
        try:
            if not os.path.isfile(file_path):
                return json.dumps({"status": "error", "message": f"File not found: {file_path}"})
            result = garmin_client.upload_activity(file_path)
            return json.dumps({
                "status": "success",
                "file": os.path.basename(file_path),
                "response": result,
            }, indent=2, default=str)
        except Exception as e:
            return json.dumps({"status": "error", "file": os.path.basename(file_path), "message": str(e)})

    @app.tool()
    async def upload_activity_folder(
        folder_path: str,
        extensions: str = "fit,gpx,tcx",
        skip_existing: bool = True,
    ) -> str:
        """Upload all activity files from a folder to Garmin Connect.

        Scans the folder for activity files and uploads each one. Useful for
        bulk-importing activities from Training Peaks Virtual or other sources.

        Args:
            folder_path: Absolute path to the folder containing activity files
            extensions: Comma-separated list of file extensions to upload (default: "fit,gpx,tcx")
            skip_existing: When True, files whose upload returns a 409 Conflict
                           (already uploaded) are counted as skipped, not errors
        """
        if not os.path.isdir(folder_path):
            return json.dumps({"status": "error", "message": f"Folder not found: {folder_path}"})

        allowed_ext = {e.strip().lower().lstrip(".") for e in extensions.split(",")}
        files = [
            f for f in sorted(os.listdir(folder_path))
            if os.path.splitext(f)[1].lstrip(".").lower() in allowed_ext
        ]

        if not files:
            return json.dumps({
                "status": "ok",
                "message": f"No files with extensions [{extensions}] found in {folder_path}",
                "total": 0,
            })

        results = []
        for filename in files:
            full_path = os.path.join(folder_path, filename)
            try:
                response = garmin_client.upload_activity(full_path)
                results.append({"file": filename, "status": "success", "response": response})
            except Exception as e:
                err_str = str(e)
                if skip_existing and "409" in err_str:
                    results.append({"file": filename, "status": "skipped", "reason": "already uploaded"})
                else:
                    results.append({"file": filename, "status": "error", "message": err_str})

        total = len(results)
        succeeded = sum(1 for r in results if r["status"] == "success")
        skipped = sum(1 for r in results if r["status"] == "skipped")
        failed = total - succeeded - skipped

        return json.dumps({
            "folder": folder_path,
            "total": total,
            "succeeded": succeeded,
            "skipped": skipped,
            "failed": failed,
            "results": results,
        }, indent=2, default=str)

    return app