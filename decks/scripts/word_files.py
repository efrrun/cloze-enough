"""Copies word files that hold most of a deck from Google Drive into pipeline/overrides, for the languages being built.

They are paid content, so they are not in this public repo. They live in "Cloze Enough/Deck builds/word_files/<code>/"
and come through the web app in drive_upload.gs (secrets DRIVE_UPLOAD_URL and DRIVE_UPLOAD_KEY). Usage:
word_files.py CODE..."""
import base64, json, os, re, sys, time, urllib.parse, urllib.request

OVERRIDES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pipeline", "overrides")


def read(code):
    """{file name: bytes} of the language's Drive folder; {} if it has none."""
    q = urllib.parse.urlencode({"key": os.environ["DRIVE_UPLOAD_KEY"], "action": "read", "path": f"word_files/{code}"})
    answer = "no answer"
    for attempt in range(1, 5):
        try:
            with urllib.request.urlopen(urllib.request.Request(os.environ["DRIVE_UPLOAD_URL"] + "?" + q, data=b""), timeout=120) as r:
                answer = r.read().decode("utf-8", "replace")
            return {name: base64.b64decode(b) for name, b in json.loads(answer).items()}
        except ValueError:
            answer = f"unexpected answer: {answer[:80]}"
        except OSError as ex:
            answer = type(ex).__name__                          # not the message: it could hold the address
        time.sleep(attempt * 5)
    raise RuntimeError(answer)


def main(codes):
    if not (os.environ.get("DRIVE_UPLOAD_URL") and os.environ.get("DRIVE_UPLOAD_KEY")):
        print("::warning::No word files: set the DRIVE_UPLOAD_URL and DRIVE_UPLOAD_KEY secrets.")
        return
    for code in codes:
        try:
            files = read(code)
        except RuntimeError as ex:
            print(f"::warning::{code}: could not read word files from Google Drive ({ex})")
            continue
        for name, data in files.items():
            if re.fullmatch(r"\w+\.tsv", name):
                with open(os.path.join(OVERRIDES, name), "wb") as f:
                    f.write(data)
                print(f"{code}: {name}, {data.count(bytes([10]))} lines")
        if not files:
            print(f"{code}: no word files in Google Drive")


if __name__ == "__main__":
    main(sys.argv[1:])
