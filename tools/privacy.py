"""Check the index or local Git history without echoing document data or credentials."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = re.compile(r'(?i)(?:^|/)(?:运行数据|00_收件箱|论文库|重复下载|待确认|论文回收站|本地备份|恢复副本|\.venv|\.env[^/]*)/|'
                     r'\.(?:sqlite3?|caj|lnk|csv|zip|log|bak|db|pem|key|jsonl|docx?|env)$')
SECRETS = re.compile(r'(?i)[a-z]:[/\\]users[/\\][^/\\]+[/\\]|wxid_\w{5,}|sk-[\w-]{24,}|gh[pousr]_\w{24,}|'
                      r'github_pat_\w{20,}|window\.paperdeskEntrance\s*=\s*["\x27][\w-]{20,}|'
                      r'-----BEGIN (?:RSA |EC )?PRIVATE KEY-----')


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def inspect(name, data, words=()):
    flags = []
    if (PRIVATE.search(name) or (name.lower().endswith('.pdf') and name != '00_安装与使用说明.pdf')
            or name.startswith('app/') and '/' in name[4:] and not name.startswith('app/托盘图标/')):
        flags.append('private file')
    if not name.endswith(('.png','.ico','.pdf')):
        text=data.decode('utf-8', 'replace')
        if SECRETS.search(text):
            flags.append('possible credential or personal path')
        if not name.startswith('tools/') and re.search(r'[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}',text):
            flags.append('email address')
        if any(w.casefold() in text.casefold() for w in words):
            flags.append('local review term')
    return flags


def check(history=False, words=()):
    revisions=git('rev-list','--all').decode().splitlines() if history else ['index']
    seen=set()
    failed=False
    for revision in revisions:
        lines=git('ls-files','-s','-z') if revision=='index' else git('ls-tree','-rz',revision)
        count=0
        for line in lines.split(b'\0'):
            if not line:continue
            meta,key=line.split(b'\t',1)
            sha=meta.split()[1 if revision=='index' else 2].decode()
            name=key.decode('utf-8')
            if (sha,name) in seen:continue
            seen.add((sha,name))
            issues=inspect(name,git('cat-file','blob',sha),words)
            count+=1
            if issues:
                failed=True
                print(revision[:10], name if 'private file' not in issues else '[private path]', ', '.join(issues))
        print(revision[:10],count,'new file versions checked')
    return failed


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--history',action='store_true')
    args=parser.parse_args()
    terms=[s.strip() for s in os.environ.get('PAPERDESK_REVIEW_TERMS','').split('|') if s.strip()]
    sys.exit(int(check(args.history,terms)))
