"""Refresh auditable public-data extracts; not invoked by the offline test suite."""
import csv
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
import httpx
from app.providers.cvm import download

root=Path(__file__).resolve().parents[1]/'tests'/'fixtures'/'cvm'
root.mkdir(parents=True,exist_ok=True)
manifest=[]
with httpx.Client(timeout=120,follow_redirects=True) as client:
    for kind,year in [('ITR',2023),('DFP',2023),('ITR',2024),('DFP',2024),('ITR',2025)]:
        relative=f'DOC/{kind}/DADOS/{kind.lower()}_cia_aberta_{year}.zip'
        source=download(relative,client)
        destination=root/source.name
        total=0
        with zipfile.ZipFile(source) as full,zipfile.ZipFile(destination,'w',compression=zipfile.ZIP_DEFLATED) as out:
            for info in full.infolist():
                if not (info.filename==f'{kind.lower()}_cia_aberta_{year}.csv' or any(f'_{s}_' in info.filename for s in ['BPA','BPP','DRE','DVA','DFC_MI','DFC_MD'])):continue
                with io.TextIOWrapper(full.open(info),encoding='latin1') as file:
                    reader=csv.DictReader(file,delimiter=';')
                    text=io.StringIO(newline='');writer=csv.DictWriter(text,reader.fieldnames,delimiter=';');writer.writeheader();count=0
                    for row in reader:
                        if int(row['CD_CVM']) in {9512,19348,17329}:writer.writerow(row);count+=1
                    if count:out.writestr(info.filename,text.getvalue().encode('latin1'));total+=count
        manifest.append({'fixture':destination.name,'source_url':'https://dados.cvm.gov.br/dados/CIA_ABERTA/'+relative,'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'companies_cvm':['9512','19348','17329'],'rows':total,'transformation':'Filtered only the listed CVM codes; original columns and values unchanged. ZIP recompressed.'})
        print(destination.name,total,flush=True)
(root/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
