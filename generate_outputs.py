"""
generate_outputs.py
Hits the running FastAPI server and saves all 20 sample output files.
Run this AFTER starting the server with: uvicorn main:app --reload
"""

import json
import os
import requests

BASE_URL = "http://localhost:8000"
OUT_DIR  = "sample_outputs"
os.makedirs(OUT_DIR, exist_ok=True)

STUDENT_IDS = [f"STU_{str(i).zfill(3)}" for i in range(1, 11)]

for sid in STUDENT_IDS:

    r = requests.post(f"{BASE_URL}/analyze/{sid}")
    if r.status_code == 200:
        with open(f"{OUT_DIR}/analyze_{sid}.json", "w") as f:
            json.dump(r.json(), f, indent=2)
        print(f"[OK] analyze_{sid}.json")
    else:
        print(f"[FAIL] analyze/{sid}  →  {r.status_code}: {r.text}")


    r = requests.post(f"{BASE_URL}/recommend/{sid}")
    if r.status_code == 200:
        with open(f"{OUT_DIR}/recommend_{sid}.json", "w") as f:
            json.dump(r.json(), f, indent=2)
        print(f"[OK] recommend_{sid}.json")
    else:
        print(f"[FAIL] recommend/{sid}  →  {r.status_code}: {r.text}")

print(f"\nDone. {len(STUDENT_IDS)*2} files saved to {OUT_DIR}/")
