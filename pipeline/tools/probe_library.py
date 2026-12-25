"""WP6: the format of the public failure library (Zenodo 16400500, CC BY 4.0). Prints readme, licence and the head of every table."""
import io
import subprocess
import sys
import urllib.request
import zipfile

subprocess.run([sys.executable, "-m", "pip", "install", "-q", "openpyxl"], check=True)
import pandas as pd  # noqa: E402

z = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen("https://zenodo.org/records/16400500/files/code.zip?download=1", timeout=120).read()))
for n in ("code/datasets/readme.txt", "code/licence.txt"):
    for line in z.read(n).decode("utf8", "replace").splitlines():
        print("TXT", line)
for n in sorted(x for x in z.namelist() if x.endswith(".xlsx")):
    try:
        for k, d in pd.read_excel(io.BytesIO(z.read(n)), sheet_name=None, header=None).items():
            d = d.dropna(how="all").dropna(axis=1, how="all")
            print("TAB", n.split("/")[2], k, d.shape, d.head(4).values.tolist(), "...", d.tail(1).values.tolist())
    except Exception as e:
        print("TAB", n, type(e).__name__, e)
for line in z.read("code/main_fun.m").decode("utf8", "replace").splitlines()[:140]:
    print("SRC", line)
