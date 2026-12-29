# SPDX-License-Identifier: AGPL-3.0-only
"""Original offline segment checks. No live provider."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from body.awake import MODEL, Store, prepare, segment, alarm, enc, read, cold, receipt

def fake(data):
    b=json.loads(data);m=b['messages']
    frame=json.loads(m[1]['content'])['body']
    prev=frame['confirmed']
    calls=[];text=''
    def add(cid,name,**args):
        calls.append(dict(id=cid,type='function',function=dict(name=name,arguments=enc(args))))
    if not prev and len(m)==2:
        add('a','observe',device='memory',action='search',query='变化 自己')
    elif not prev:
        out=json.loads(m[-1]['content'])
        assert m[-1]['tool_call_id']=='a' and out['receipt']['addresses']==[] and out['receipt']['status']=='empty'
        assert dict(address='R19',cue='变化') in out['incidental']
        add('b','observe',device='memory',action='read',address='R19')
        add('c','act',device='memory',action='append',text='独一份')
    elif prev[-1]['step']==1:
        assert len(m)==2 and '变化的是环境' in prev[-1]['receipts'][0]['original']
        text='没有'
    else:
        assert prev[-1]['register']=='没有' and prev[-1]['incidental']
        add('d','act',device='rest',action='rest')
    msg=dict(role='assistant',content=text,reasoning_content='private-test'* (600 if text else 1),tool_calls=calls)
    return dict(model=MODEL,peak=False,usage=dict(prompt_tokens=20,completion_tokens=3),
                choices=[dict(message=msg,finish_reason='tool_calls' if calls else 'stop')])


def check():
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'state'
        prepare(p,2);segment(p,fake,2)
        subprocess.run([sys.executable,'-B',__file__,'offline-resume',str(p)],check=True)
        segment(p,lambda _:1/0)
        t=Store(p)
        assert t.load('core')[1]['status']=='rest' and read(t,'R23')=='独一份' and not read(t,'R24')
        assert [json.loads(x[0])['cold'] for x in t.db.execute('select info from usage order by k')]==[True,False,True,True]
        assert 'private-test' not in str(list(t.db.iterdump()))
        t.db.close()
        assert not alarm(p,20)
        t=Store(p);g,h=t.load('core');h['wake_at']=30;t.save('core',g,h);t.db.close()
        assert not alarm(p,29) and alarm(p,30) and not alarm(p,30)
        assert receipt('test',['read','R999',None])['status']=='unavailable'
        p=Path(d)/'empty'
        prepare(p,3);t=Store(p)
        body=json.loads(cold(t,t.load('core')[1])[1]['content'])['body']
        assert body['loaded_entries']==[] and read(t,'R1') and body['scope']=='current window only'
        t.db.close()
        for why in ['unknown','pending']:
            p=Path(d)/why;prepare(p,0)
            try:segment(p,lambda _:None if why=='unknown' else 1/0)
            except ZeroDivisionError:pass
            segment(p,lambda _:1/0)
            assert not alarm(p,100)
            t=Store(p)
            try:assert t.load('core')[1]['status']==why
            finally:t.db.close()
    print('PASS empty vs association, explicit read, subprocess restore once, byte rollover, awake/rest, unknown',flush=True)

if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError("checks require assertions")
    if len(sys.argv) == 1:
        check()
    elif len(sys.argv) == 3 and sys.argv[1] == "offline-resume":
        segment(Path(sys.argv[2]), fake)
    else:
        raise SystemExit(2)
