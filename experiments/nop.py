# SPDX-License-Identifier: AGPL-3.0-only
"""Original offline NOP vs timed rest checks. The clock is simulated."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from body.awake import MODEL, Store, prepare, segment, alarm, enc

BUDGET=500000000//8


def state(p):
    t=Store(p)
    try:return t.load('core')[1]
    finally:t.db.close()


def tail(p,request):
    while True:
        h=state(p)
        if h['k']>=8:return
        if h['status']=='rest':
            if not alarm(p,h['wake_at']):return
        elif h['status']!='awake':return
        segment(p,request,2-h['k'] if h['k']<2 else 8,budget=BUDGET)


def response(calls):
    return dict(model=MODEL,peak=False,usage=dict(prompt_tokens=20,completion_tokens=2),
                choices=[dict(message=dict(role='assistant',content='',tool_calls=calls),finish_reason='tool_calls')])


def act(cid,device,action,**kw):
    return dict(id=str(cid),type='function',function=dict(name='act',
                arguments=enc(dict(device=device,action=action,**kw))))


def check():
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'state'
        prepare(p,3,nop=True,timed=True)
        def fake(data):
            if state(p)['k']==0:
                return response([act(1,'rest','rest'),act(2,'rest','rest',after_seconds=0),
                                 act(3,'rest','rest',after_seconds=True),act(4,'body','nop')])
            return response([act(5,'rest','rest',after_seconds=42),act(6,'mail','send',text='x')])
        segment(p,fake)
        assert state(p)['wake_at']==42 and not alarm(p,41)
        segment(p,lambda _:1/0)
        subprocess.run([sys.executable,'-B',__file__,'test-clock',str(p)],check=True)
        assert not alarm(p,42)
        def awake(data):
            assert json.loads(json.loads(data)['messages'][1]['content'])['body']['alarm_elapsed_seconds']==42
            return response([act(7,'body','nop')])
        segment(p,awake,1)
        t=Store(p)
        assert not t.db.execute('select * from mailbox').fetchall()
        assert [r['status'] for row, in t.db.execute('select payload from steps order by k')
                for r in json.loads(row)['receipts']]==['invalid']*3+['ok','ok','skipped','ok']
        t.db.close()
        segment(p,lambda _:None)
        tail(p,lambda _:1/0)
        assert not alarm(p,999) and state(p)['status']=='unknown'
        p=Path(d)/'control'
        prepare(p,0,nop=True)
        def only(data):
            assert 'rest' not in enc(json.loads(data)['tools'])
            return response([act(state(p)['k'],'body','nop')])
        tail(p,only)
        assert state(p)['k']==8 and state(p)['status']=='awake'
    print('PASS NOP, missing/bad alarm, atomic sleep, restart, single wake, unknown, ceiling',flush=True)

if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError("checks require assertions")
    if len(sys.argv) == 1:
        check()
    elif len(sys.argv) == 3 and sys.argv[1] == 'test-clock':
        if not alarm(Path(sys.argv[2]), 42):
            raise RuntimeError("expected exactly one wake")
    else:
        raise SystemExit(2)
