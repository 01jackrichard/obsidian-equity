import argparse
from .db import SessionLocal, User
from .auth import hasher, issue_token
from sqlalchemy import select

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('command',choices=['invite-owner']); parser.add_argument('--email',required=True)
    args=parser.parse_args()
    with SessionLocal.begin() as db:
        if db.scalar(select(User).where(User.role=='owner')): raise SystemExit('Owner exists; use authenticated invitations')
        token=issue_token(db,args.email,'invite','owner',48)
        print('Owner invitation token (deliver privately): '+token)
if __name__=='__main__': main()
