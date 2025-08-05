import os
import json
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from google.auth.transport.requests import Request
import google.oauth2.credentials

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
CLIENT_SECRETS_FILE = "client_secrets.json"
TOKEN_FILE = "token.json"

def get_authenticated_service():
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = google.oauth2.credentials.Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CLIENT_SECRETS_FILE, SCOPES)
            creds = flow.run_console()
        with open(TOKEN_FILE, "w") as token:
            token.write(creds.to_json())
    return build("youtube", "v3", credentials=creds)

def upload_to_youtube(video_path, title, description, tags):
    try:
        youtube = get_authenticated_service()
        if isinstance(tags, str):
            tags_list = [tag.strip() for tag in tags.split() if tag.strip()]
        elif isinstance(tags, list):
            tags_list = tags
        else:
            tags_list = []

        request = youtube.videos().insert(
            part="snippet,status",
            body={
                "snippet": {
                    "title": title,
                    "description": description,
                    "tags": tags_list
                },
                "status": {
                    "privacyStatus": "public"
                }
            },
            media_body=MediaFileUpload(video_path, chunksize=-1, resumable=True)
        )
        response = None
        while response is None:
            status, response = request.next_chunk()
            if status:
                print(f"رفع الفيديو {int(status.progress() * 100)}%")
        video_id = response['id']
        print(f"[✓] تم رفع الفيديو على YouTube: {video_id}")
        return video_id
    except Exception as e:
        print(f"[!] حدث خطأ أثناء رفع الفيديو: {e}")
        return None


if __name__ == "__main__":
    video_path = "path/to/your/video.mp4"
    title = "عنوان الفيديو"
    description = "وصف الفيديو"
    tags = ["هاشتاق1", "هاشتاق2"]
    upload_to_youtube(video_path, title, description, tags)
