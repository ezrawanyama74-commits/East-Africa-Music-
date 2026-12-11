import os
import zipfile

def create_bundle(output_zip="EAM_WebApp_Bundle.zip"):
    files_to_pack = ["index.html", "manifest.json", "sw.js", "icons/eam-logo.svg"]
    with zipfile.ZipFile(output_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in files_to_pack:
            if os.path.exists(rel):
                zf.write(rel, arcname=f"eam/{rel}")
    print(f"Created lightweight bundle: {os.path.abspath(output_zip)}")

if __name__ == "__main__":
    create_bundle()
