import argparse
from datetime import date
from sqlalchemy import select
from app.database import Session
from app.models import BackupArtifact
from app.services.backup import run_backup,verify_restore
from app.services.locking import pipeline_lock

if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Backup cifrado e restauração em banco temporário, sem sobrescrever produção')
    parser.add_argument('--day',type=date.fromisoformat,default=date.today())
    parser.add_argument('--verify-latest',action='store_true')
    args=parser.parse_args()
    with Session() as db,pipeline_lock(db) as acquired:
        if not acquired:raise SystemExit('Pipeline em execução; tente após a conclusão')
        if args.verify_latest:
            artifact=db.scalar(select(BackupArtifact).order_by(BackupArtifact.backup_date.desc()).limit(1))
            if artifact is None:raise SystemExit('Nenhum backup disponível')
            print(verify_restore(db,artifact))
        else:
            artifact=run_backup(db,args.day)
            print({'filename':artifact.filename,'bytes':artifact.size_bytes,'sha256':artifact.sha256,'uploaded':artifact.uploaded})
