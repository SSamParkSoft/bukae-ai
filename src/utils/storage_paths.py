def build_source_video_storage_key(job_id: str) -> str:
    return f"sources/{job_id}/source_video.mp4"


def build_thumbnail_storage_key(job_id: str) -> str:
    return f"sources/{job_id}/thumbnail.jpg"


def build_scene_capture_storage_key(job_id: str, scene_number: int) -> str:
    return f"sources/{job_id}/scene_captures/scene_{int(scene_number):03d}.jpg"


def build_source_metadata_storage_key(job_id: str) -> str:
    return f"sources/{job_id}/source_metadata.json"


def build_artifact_storage_key(job_id: str, filename: str) -> str:
    return f"artifacts/{job_id}/{filename}"


def build_artifact_manifest_storage_key(job_id: str) -> str:
    return build_artifact_storage_key(job_id, "artifact_manifest.json")
