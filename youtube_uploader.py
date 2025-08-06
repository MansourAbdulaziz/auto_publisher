import os
import json
import logging
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from google.auth.transport.requests import Request
import google.oauth2.credentials
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    filename='app.log',
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
CLIENT_SECRETS_FILE = os.path.join(os.path.expanduser('~'), '.youtube_token', 'client_secrets.json')
TOKEN_FILE = os.path.join(os.path.expanduser('~'), '.youtube_token', 'token.json')

def get_authenticated_service():
    """
    Authenticates with YouTube API and returns a service object.

    Returns:
        Resource: Authenticated YouTube API service instance.
    """
    os.makedirs(os.path.dirname(TOKEN_FILE), exist_ok=True)
    creds = None

    if os.path.exists(TOKEN_FILE):
        try:
            creds = google.oauth2.credentials.Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
        except Exception as e:
            logging.error(f"Failed to load token.json: {e}")

    if not creds or not creds.valid:
        try:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                client_secrets_json = os.getenv('YOUTUBE_CLIENT_SECRETS_JSON')
                if not client_secrets_json:
                    raise ValueError("YOUTUBE_CLIENT_SECRETS_JSON environment variable not set")
                os.makedirs(os.path.dirname(CLIENT_SECRETS_FILE), exist_ok=True)
                with open(CLIENT_SECRETS_FILE, 'w') as f:
                    f.write(client_secrets_json)
                flow = InstalledAppFlow.from_client_secrets_file(CLIENT_SECRETS_FILE, SCOPES)
                creds = flow.run_console()
            with open(TOKEN_FILE, 'w') as token:
                token.write(creds.to_json())
        except Exception as e:
            logging.error(f"YouTube authentication failed: {e}")
            raise
    return build("youtube", "v3", credentials=creds)

@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=4, max=10),
    retry=retry_if_exception_type(Exception)
)
def upload_video_to_youtube(video_path, title, description, tags):
    """
    Uploads a video to YouTube.

    Args:
        video_path (str): Path to the video file.
        title (str): Video title.
        description (str): Video description.
        tags (str or list): Video tags or hashtags.

    Returns:
        str: YouTube video ID, or None if upload fails.
    """
    if not os.path.exists(video_path):
        logging.error(f"Video file not found: {video_path}")
        return None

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
                logging.info(f"Uploading {os.path.basename(video_path)}: {int(status.progress() * 100)}%")
        video_id = response['id']
        logging.info(f"Successfully uploaded video to YouTube: {video_id}")
        return video_id
    except Exception as e:
        logging.error(f"Failed to upload video {os.path.basename(video_path)}: {e}")
        return None

if __name__ == "__main__":
    video_path = "path/to/your/video.mp4"
    title = "عنوان الفيديو"
    description = "وصف الفيديو"
    tags = ["هاشتاق1", "هاشتاق2"]
    upload_video_to_youtube(video_path, title, description, tags)