"""Independent Pod-local deadline: survive loss of the application server.

Starts BEFORE setup. Never logs credentials. Deletes only RUNPOD_POD_ID, never a volume.
Outputs live on the network volume even if the project server is unreachable.
The parent stops dispatching before the deadline; grace allows a full job + saving.
"""
import json
import os
import time
import urllib.error
import urllib.request

deadline = float(os.environ['IMAGEGEN_HARD_DEADLINE'])
pod_id = os.environ['RUNPOD_POD_ID']
token = os.environ['RUNPOD_API_KEY']
while time.time() < deadline:
    time.sleep(min(30, max(0, deadline-time.time())))
# The grace window is already included in the absolute deadline. At this point any
# stuck computation has exceeded the explicit per-job timeout, so interrupt it.
try:
    request = urllib.request.Request('http://127.0.0.1:8189/interrupt', data=b'{}',
                                     headers={'Content-Type': 'application/json'})
    urllib.request.urlopen(request, timeout=5).close()
except Exception:
    pass
time.sleep(5)
while True:
    try:
        request = urllib.request.Request('https://rest.runpod.io/v1/pods/' + pod_id, method='DELETE',
                                         headers={'Authorization': 'Bearer ' + token})
        urllib.request.urlopen(request, timeout=20).close()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            break
    except Exception:
        pass
    time.sleep(30)
