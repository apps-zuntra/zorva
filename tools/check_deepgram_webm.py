"""Send a recording straight to Deepgram (no Whisper fallback) and print what comes back."""
import sys
from pathlib import Path
import httpx
from app.config import settings
from app.transcription.deepgram_service import DEEPGRAM_URL, DeepgramService

svc = DeepgramService()
path = Path(sys.argv[1])
params = {
    'model': svc.model,
    'smart_format': 'true',
    'diarize': 'true',
    'utterances': 'true',
    'multichannel': 'true',
    'language': settings.deepgram_language,
}
headers = {'Authorization': f'Token {svc.api_key}', 'Content-Type': 'audio/webm'}
r = httpx.post(DEEPGRAM_URL, params=params, headers=headers, content=path.read_bytes(), timeout=600)
print('HTTP', r.status_code)
data = r.json()
print('channels in file:', data.get('metadata', {}).get('channels'))
utts = data.get('results', {}).get('utterances') or []
print('utterances:', len(utts))
if utts:
    print('utterance keys:', sorted(utts[0].keys()))
    for u in utts[:8]:
        print(u.get('channel'), u.get('speaker'), round(u['start'], 1), u['transcript'][:80])
