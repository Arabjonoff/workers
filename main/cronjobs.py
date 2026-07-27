import os
import gzip
import shutil
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

from django.conf import settings

from .models import WorkerProfile, Day, Work, Company, Backup

def create_day():
    for i in WorkerProfile.objects.filter(active=True).distinct():
        day = Day.objects.create(worker=i)
        for n in i.works.all():
            Work.objects.create(
                category=n,
                day=day
            )


def check_subscriptions():
    """Obuna muddati o'tgan korxonalarni avtomatik bloklaydi."""
    expired = Company.objects.filter(is_active=True, end_date__isnull=False, end_date__lt=date.today())
    count = expired.count()
    expired.update(is_active=False)
    if count:
        Backup.objects.create(info=f"{count} ta korxona obunasi tugagani uchun avtomatik bloklandi ({date.today()})")
    return count


BACKUP_RETENTION_DAYS = 14


def run_backup():
    """Baza (PostgreSQL: pg_dump, SQLite: fayl nusxasi) va `media/` papkasining
    zaxira nusxasini `BASE_DIR/backups/` papkasiga oladi, `BACKUP_RETENTION_DAYS`
    kundan eski nusxalarni o'chiradi. Har kuni ishga tushirish uchun `CRONJOBS`ga
    qo'shilgan (`config/settings.py`). Faqat mahalliy diskka yozadi — bu server
    ichidagi baxtsiz hodisadan (qo'lda o'chirish, buzilish) himoya qiladi, lekin
    serverning o'zi nobud bo'lsa yordam bermaydi; uzoq muddatda backups/ papkasini
    serverdan tashqariga (masalan boshqa serverga yoki bulutga) ko'chirish tavsiya
    etiladi."""
    backup_dir = Path(settings.BASE_DIR) / 'backups'
    backup_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    db = settings.DATABASES['default']

    try:
        if db['ENGINE'] == 'django.db.backends.postgresql':
            dump_path = backup_dir / f'db_{stamp}.sql.gz'
            env = os.environ.copy()
            env['PGPASSWORD'] = db['PASSWORD']
            proc = subprocess.run(
                ['pg_dump', '-h', str(db.get('HOST') or '127.0.0.1'),
                 '-p', str(db.get('PORT') or '5432'), '-U', db['USER'], db['NAME']],
                stdout=subprocess.PIPE, env=env, check=True
            )
            with gzip.open(dump_path, 'wb') as f:
                f.write(proc.stdout)
        else:
            db_path = Path(db['NAME'])
            if db_path.exists():
                shutil.copy(db_path, backup_dir / f'db_{stamp}.sqlite3')

        media_root = Path(settings.MEDIA_ROOT)
        if media_root.exists() and any(media_root.iterdir()):
            shutil.make_archive(str(backup_dir / f'media_{stamp}'), 'gztar', root_dir=str(media_root))

        cutoff = datetime.now() - timedelta(days=BACKUP_RETENTION_DAYS)
        for f in backup_dir.iterdir():
            if f.is_file() and datetime.fromtimestamp(f.stat().st_mtime) < cutoff:
                f.unlink()

        Backup.objects.create(info=f"Zaxira nusxa muvaffaqiyatli olindi ({stamp})")
    except Exception as error:
        Backup.objects.create(info=f"Zaxira nusxa XATOSI: {error}")