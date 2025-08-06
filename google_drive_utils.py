import os
import io
import json
import logging
import mimetypes
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
import pickle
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

SCOPES = ['https://www.googleapis.com/auth/drive.readonly']

def authenticate_drive():
    """
    Authenticates with Google Drive API and returns a service object.

    Returns:
        Resource: Authenticated Google Drive API service instance.
    """
    creds = None
    token_path = os.path.join(os.path.expanduser('~'), '.google_drive_token', 'token.pickle')
    os.makedirs(os.path.dirname(token_path), exist_ok=True)

    if os.path.exists(token_path):
        try:
            with open(token_path, 'rb') as token:
                creds = pickle.load(token)
        except Exception as e:
            logging.error(f"Failed to load token.pickle: {e}")

    if not creds or not creds.valid:
        try:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                credentials_json = os.getenv('GOOGLE_CREDENTIALS_JSON')
                if not credentials_json:
                    raise ValueError("GOOGLE_CREDENTIALS_JSON environment variable not set")
                credentials_path = os.path.join(os.path.expanduser('~'), '.google_drive_token', 'credentials.json')
                os.makedirs(os.path.dirname(credentials_path), exist_ok=True)
                with open(credentials_path, 'w') as f:
                    f.write(credentials_json)
                flow = InstalledAppFlow.from_client_secrets_file(credentials_path, SCOPES)
                creds = flow.run_local_server(port=0)
            with open(token_path, 'wb') as token:
                pickle.dump(creds, token)
        except Exception as e:
            logging.error(f"Authentication failed: {e}")
            raise
    return build('drive', 'v3', credentials=creds)

@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=4, max=10),
    retry=retry_if_exception_type(Exception)
)
def download_videos_from_drive(service, folder_id, local_folder):
    """
    Downloads all MP4 videos from a specified Google Drive folder to a local folder.

    Args:
        service: Authenticated Google Drive API service instance.
        folder_id (str): ID of the Google Drive folder.
        local_folder (str): Path to the local folder for saving videos.

    Returns:
        list: List of downloaded video filenames.
    """
    os.makedirs(local_folder, exist_ok=True)
    query = f"'{folder_id}' in parents and mimeType='video/mp4' and trashed=false"
    downloaded = []

    try:
        results = service.files().list(q=query, pageSize=100, fields="files(id, name, mimeType)").execute()
        files = results.get('files', [])

        for file in files:
            file_path = os.path.join(local_folder, file['name'])
            # Verify file type
            mime_type, _ = mimetypes.guess_type(file['name'])
            if mime_type != 'video/mp4':
                logging.warning(f"Skipping non-MP4 file: {file['name']}")
                continue

            try:
                request = service.files().get_media(fileId=file['id'])
                with io.FileIO(file_path, 'wb') as fh:
                    downloader = MediaIoBaseDownload(fh, request)
                    done = False
                    while not done:
                        status, done = downloader.next_chunk()
                        logging.info(f"Downloading {file['name']}: {int(status.progress() * 100)}%")
                downloaded.append(file['name'])
                logging.info(f"Successfully downloaded video: {file['name']}")
            except Exception as e:
                logging.error(f"Failed to download {file['name']}: {e}")
                continue

        return downloaded
    except Exception as e:
        logging.error(f"Error querying Google Drive: {e}")
        raise