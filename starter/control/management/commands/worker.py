from django.core.management.base import BaseCommand
import time,traceback
from django.db import close_old_connections
from control.worker import tick
class Command(BaseCommand):
    def add_arguments(self,parser):parser.add_argument('--once',action='store_true')
    def handle(self,**kwargs):
        while True:
            close_old_connections()
            try:
                tick()
                from pathlib import Path
                Path('/tmp/heartbeat').touch()
            except Exception as exc:
                if kwargs['once']:raise
                print('{"job":"worker","error":"'+type(exc).__name__+'"}',flush=True)
            if kwargs['once']:return
            time.sleep(5)
