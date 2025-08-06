import os
import time
import json
import logging
import schedule
from google_drive_utils import authenticate_drive, download_videos_from_drive
from youtube_uploader import upload_video_to_youtube, get_authenticated_service
from googleapiclient.errors import HttpError
import shutil

# Configure logging
logging.basicConfig(
    filename='app.log',
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

CONFIG = {
    "short_drive_folder_id": "1bPHAiHaVLx0ty-YYTqaE7U5zLsYpKv4G",
    "long_drive_folder_id": "1oDFWdnk8T1-7zZUlcXRt_mt9tmS_6q_V",
    "published_path": "published",
    "short_videos_path": "short_videos",
    "long_videos_path": "long_videos",
    "short_publish_times": [
        "10:00", "11:30", "13:00", "14:30",
        "16:00", "17:30", "19:00", "20:30",
        "22:00", "23:30"
    ],
    "long_publish_times": ["17:59", "23:59"],
    "metadata_file": "metadata.json"
}

def load_metadata():
    """
    Loads metadata from the metadata file.

    Returns:
        dict: Metadata dictionary, or empty dict if file doesn't exist or is corrupted.
    """
    if os.path.exists(CONFIG["metadata_file"]):
        try:
            with open(CONFIG["metadata_file"], "r", encoding="utf-8") as f:
                return json.load(f)
        except json.JSONDecodeError as e:
            logging.error(f"Failed to load metadata.json: {e}")
            return {}
    return {}

def save_metadata(metadata):
    """
    Saves metadata to the metadata file.

    Args:
        metadata (dict): Metadata to save.
    """
    try:
        with open(CONFIG["metadata_file"], "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2, ensure_ascii=False)
    except Exception as e:
        logging.error(f"Failed to save metadata.json: {e}")

def get_video_metadata(filename, metadata):
    """
    Retrieves metadata for a video file.

    Args:
        filename (str): Name of the video file.
        metadata (dict): Metadata dictionary.

    Returns:
        dict: Video metadata with default values if not found.
    """
    default_metadata = {
        "title": os.path.splitext(filename)[0],
        "description": "",
        "hashtags": ""
    }
    return metadata.get(filename, default_metadata)

def clean_temp_folders():
    """
    Cleans temporary video folders to prevent accumulation in ephemeral filesystem.
    """
    for folder in [CONFIG["short_videos_path"], CONFIG["long_videos_path"], CONFIG["published_path"]]:
        if os.path.exists(folder):
            for filename in os.listdir(folder):
                file_path = os.path.join(folder, filename)
                try:
                    if os.path.isfile(file_path):
                        os.unlink(file_path)
                    elif os.path.isdir(file_path):
                        shutil.rmtree(file_path)
                    logging.info(f"Cleaned {file_path} from {folder}")
                except Exception as e:
                    logging.error(f"Failed to clean {file_path}: {e}")

def publish_video(video_path, metadata, is_short=False):
    """
    Publishes a video to YouTube and updates metadata.

    Args:
        video_path (str): Path to the video file.
        metadata (dict): Metadata dictionary.
        is_short (bool): Whether the video is a short.
    """
    filename = os.path.basename(video_path)
    data = get_video_metadata(filename, metadata)

    # Validate metadata
    if not data["title"]:
        data["title"] = os.path.splitext(filename)[0]
        logging.warning(f"No title provided for {filename}. Using filename as title.")

    # Add #Shorts tag for short videos
    tags = data.get("hashtags", "")
    if is_short and "#Shorts" not in tags:
        tags = f"{tags} #Shorts".strip()

    try:
        video_id = upload_video_to_youtube(video_path, data['title'], data['description'], tags)
        if video_id:
            metadata[filename] = {
                "title": data['title'],
                "description": data['description'],
                "hashtags": tags,
                "video_id": video_id
            }
            save_metadata(metadata)

            os.makedirs(CONFIG["published_path"], exist_ok=True)
            dest = os.path.join(CONFIG["published_path"], filename)
            shutil.move(video_path, dest)
            logging.info(f"Published and moved video: {filename}")
    except Exception as e:
        logging.error(f"Failed to publish video {filename}: {e}")

def publish_next_short(metadata, service):
    """
    Downloads and publishes the next short video.

    Args:
        metadata (dict): Metadata dictionary.
        service: Authenticated Google Drive API service instance.
    """
    try:
        download_videos_from_drive(service, CONFIG["short_drive_folder_id"], CONFIG["short_videos_path"])
        shorts = sorted([f for f in os.listdir(CONFIG["short_videos_path"]) if f.endswith('.mp4')])
        if shorts:
            video = os.path.join(CONFIG["short_videos_path"], shorts[0])
            publish_video(video, metadata, is_short=True)
        else:
            logging.info("No short videos available to publish.")
    except Exception as e:
        logging.error(f"Error in publish_next_short: {e}")

def publish_next_long(metadata, service):
    """
    Downloads and publishes the next long video.

    Args:
        metadata (dict): Metadata dictionary.
        service: Authenticated Google Drive API service instance.
    """
    try:
        download_videos_from_drive(service, CONFIG["long_drive_folder_id"], CONFIG["long_videos_path"])
        longs = sorted([f for f in os.listdir(CONFIG["long_videos_path"]) if f.endswith('.mp4')])
        if longs:
            video = os.path.join(CONFIG["long_videos_path"], longs[0])
            publish_video(video, metadata)
        else:
            logging.info("No long videos available to publish.")
    except Exception as e:
        logging.error(f"Error in publish_next_long: {e}")

def is_video_still_available(video_id):
    """
    Checks if a video is still available on YouTube.

    Args:
        video_id (str): YouTube video ID.

    Returns:
        bool: True if video exists, False otherwise.
    """
    try:
        youtube = get_authenticated_service()
        request = youtube.videos().list(part="id", id=video_id)
        response = request.execute()
        return len(response.get("items", [])) > 0
    except HttpError as e:
        logging.error(f"Error checking video {video_id}: {e}")
        return False

def requeue_deleted_videos(metadata, service):
    """
    Requeues deleted videos from published folder to short videos folder.

    Args:
        metadata (dict): Metadata dictionary.
        service: Authenticated Google Drive API service instance.
    """
    logging.info("Checking for deleted videos...")
    for filename, info in list(metadata.items()):
        video_id = info.get("video_id")
        if video_id and not is_video_still_available(video_id):
            logging.info(f"Video '{filename}' was deleted from YouTube. Requeuing...")
            published_path = os.path.join(CONFIG["published_path"], filename)
            short_path = os.path.join(CONFIG["short_videos_path"], filename)
            try:
                os.makedirs(CONFIG["short_videos_path"], exist_ok=True)
                if os.path.exists(published_path):
                    shutil.move(published_path, short_path)
                    logging.info(f"Moved {filename} to short_videos folder.")
            except Exception as e:
                logging.error(f"Failed to requeue {filename}: {e}")

def main():
    """
    Main function to set up and run the YouTube publishing script.
    """
    logging.info("Starting YouTube auto-publishing script...")
    # Ensure directories exist
    for folder in [CONFIG["published_path"], CONFIG["short_videos_path"], CONFIG["long_videos_path"]]:
        os.makedirs(folder, exist_ok=True)

    metadata = load_metadata()

    try:
        service = authenticate_drive()
        requeue_deleted_videos(metadata, service)

        # Schedule short videos
        for t in CONFIG["short_publish_times"]:
            schedule.every().day.at(t).do(publish_next_short, metadata, service)

        # Schedule long videos
        for t in CONFIG["long_publish_times"]:
            schedule.every().day.at(t).do(publish_next_long, metadata, service)

        # Schedule periodic cleanup of temporary folders
        schedule.every().day.at("00:00").do(clean_temp_folders)

        while True:
            try:
                schedule.run_pending()
                time.sleep(10)
            except Exception as e:
                logging.error(f"Error in main loop: {e}")
                time.sleep(60)  # Wait before retrying
    except Exception as e:
        logging.error(f"Fatal error in main: {e}")
        raise

if __name__ == "__main__":
    main()