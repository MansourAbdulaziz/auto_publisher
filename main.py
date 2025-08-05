import os
import time
import json
import schedule
from google_drive_utils import download_videos_from_drive
from youtube_uploader import upload_video_to_youtube
from googleapiclient.errors import HttpError
from youtube_uploader import get_authenticated_service
import shutil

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
    if os.path.exists(CONFIG["metadata_file"]):
        with open(CONFIG["metadata_file"], "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def get_video_metadata(filename, metadata):
    return metadata.get(filename, {
        "title": os.path.splitext(filename)[0],
        "description": "",
        "hashtags": ""
    })

def publish_video(video_path, metadata):
    filename = os.path.basename(video_path)
    data = get_video_metadata(filename, metadata)
    video_id = upload_video_to_youtube(video_path, data['title'], data['description'], data.get('hashtags', ''))

    if video_id:
        metadata[filename] = {
            "title": data['title'],
            "description": data['description'],
            "hashtags": data.get('hashtags', ''),
            "video_id": video_id
        }
        with open(CONFIG["metadata_file"], "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2, ensure_ascii=False)

        dest = os.path.join(CONFIG["published_path"], filename)
        os.rename(video_path, dest)

def publish_next_short(metadata):
    from google_drive_utils import authenticate_drive
    service = authenticate_drive()
    download_videos_from_drive(service, CONFIG["short_drive_folder_id"], CONFIG["short_videos_path"])
    shorts = sorted(os.listdir(CONFIG["short_videos_path"]))
    if shorts:
        video = os.path.join(CONFIG["short_videos_path"], shorts[0])
        publish_video(video, metadata)

def publish_long(metadata):
    from google_drive_utils import authenticate_drive
    service = authenticate_drive()
    download_videos_from_drive(service, CONFIG["long_drive_folder_id"], CONFIG["long_videos_path"])
    longs = sorted(os.listdir(CONFIG["long_videos_path"]))
    if longs:
        video = os.path.join(CONFIG["long_videos_path"], longs[0])
        publish_video(video, metadata)

def main():
    print("🔄 بدء تنفيذ سكربت النشر التلقائي على YouTube...")
    metadata = load_metadata()
    requeue_deleted_videos(metadata)

    for t in CONFIG["long_publish_times"]:
        schedule.every().day.at(t).do(publish_next_long, metadata)

    while True:
        schedule.run_pending()
        time.sleep(10)

def is_video_still_available(video_id):
    try:
        youtube = get_authenticated_service()
        request = youtube.videos().list(part="id", id=video_id)
        response = request.execute()
        return len(response.get("items", [])) > 0
    except HttpError as e:
        print(f"[!] خطأ أثناء التحقق من حالة الفيديو {video_id}: {e}")
        return False

def requeue_deleted_videos(metadata):
    print("🔍 التحقق من الفيديوهات المحذوفة...")
    for filename, info in metadata.items():
        video_id = info.get("video_id")
        if video_id and not is_video_still_available(video_id):
            print(f"[↩] الفيديو '{filename}' تم حذفه من YouTube. إعادة جدولته...")
            published_path = os.path.join(CONFIG["published_path"], filename)
            short_path = os.path.join(CONFIG["short_videos_path"], filename)
            if os.path.exists(published_path):
                shutil.move(published_path, short_path)

if __name__ == "__main__":
    main()