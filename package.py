"""Build a clean release from the project root. Uses a positive file list."""
from pathlib import Path
import zipfile,hashlib,os
os.chdir(Path(__file__).resolve().parent)
files=[Path(x) for x in """START_HERE.md STATUS.md AI_HANDOFF.md DEPENDENCIES.md README.md
Install.cmd Setup.ps1 JobScout.cmd jobscout.py package.py Cargo.toml src/main.rs src/boards.rs src/portals.rs src/sitemap.rs
requirements.txt offline.txt history.py rules.py identity.py fields.py match.py legacy.py browser.py reference.py compare.py
test_pipeline.py test_scout.py test_rules.py test_identity.py test_fields.py test_match.py
report.py coverage.py employers.json locations.json title_cases.json matching.json sponsors.json first.json evidence.json
history.sqlite Pilot_results.xlsx Employer_coverage.xlsx benchmark.json http.json""".split()]
if Path('Cargo.lock').exists():files.append(Path('Cargo.lock'))
for pattern in ('wheels/*.whl','research/*.xlsx','research/legacy/*.py','research/legacy/*.md','research/legacy/*.json','audit/*.md'):
    files.extend(sorted(Path('.').glob(pattern)))
manifest=Path('SHA256SUMS.txt')
manifest.write_text(''.join(hashlib.sha256(f.read_bytes()).hexdigest()+'  '+f.as_posix()+'\n' for f in files),encoding='utf8')
files.append(manifest)
dest=Path(os.getenv('SCOUT_PACKAGE','../JobScout.zip'))
dest.parent.mkdir(parents=True,exist_ok=True)
with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
    for f in files:z.write(f,'JobScout/'+f.as_posix())
with zipfile.ZipFile(dest) as z:
    if z.testzip() is not None:raise RuntimeError("archive CRC error")
    print(len(z.namelist()),dest.stat().st_size)
