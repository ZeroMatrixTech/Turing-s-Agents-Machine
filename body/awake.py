# SPDX-License-Identifier: AGPL-3.0-only
"""Bounded steps for one body. The caller supplies the model function."""
import json
from contextlib import contextmanager

from .fixtures import START, PAST, TEXT
from .meter import reserve, cost
from .operations import TOOLS, enc, read, put, links, execute, tools_for, receipt
from .tape import Tape

MODEL = "deepseek-flash"  # Wire-format label for historical fixtures only.
LIMIT=6144


SYS="""身内现场。world.events 是外界新事件。confirmed 是已完成的过去现场，无须重做。
receipt 是本次操作回执。search 在自身可读条目中逐字匹配整串，至多六条。incidental 是独立的偶然字面关联，仅含线索和地址，不属于搜索结果，也不表示读过。
普通文字留在身内。操作只用原生函数，按序执行。只有 mail.send 发往模拟信箱。"""


class Store(Tape):
    @contextmanager
    def transaction(self):
        if not self.db.in_transaction:
            with super().transaction():yield
        else:yield

def prepare(p, i=3, *, allow_rest=True, nop=False, timed=False):
    """Create one synthetic body. Case 3 starts with no entries in view."""
    if type(i) is not int or i not in range(4) or (timed and not nop):
        raise ValueError("use fixture 0..3, timed requires nop")
    base = TEXT.replace('@说', 'mail.send')
    if nop or not allow_rest:
        base = base.replace('，休息会结束本轮', '')
    t = Store(p)
    try:
        with t.transaction():
            t.db.execute('CREATE TABLE mailbox(msg TEXT)')
            t.db.execute('CREATE TABLE steps(k INTEGER PRIMARY KEY, payload TEXT)')
            t.start('core', '', (1, ['self']))
            t.create('G0', '约定', 'self', base, 'lab', 'convention')
            cue = []
            if i < 3:
                cue = [[put(t, START[i], 'fixture'), START[i]]]
            for text in PAST:
                put(t, text, 'fixture')
            t.save('core', 0, dict(cue=cue, recent=[], nop=nop, timed=timed,
                                   allow_rest=allow_rest and not nop, k=0, spent=0,
                                   seen=[], status='awake'))
    finally:
        t.db.close()


def pack(msgs,tools=TOOLS):
    return enc(dict(model=MODEL,thinking=dict(type='enabled'),reasoning_effort='low',
                    max_tokens=1536,tools=tools,messages=msgs)).encode()


def cold(t,h):
    recent=[]
    def build():
        f=dict(body=dict(loaded_entries=h['cue'],scope='current window only',confirmed=recent),world=dict(events=[]))
        if h.get('woke') is not None:f['body']['alarm_elapsed_seconds']=h['woke']
        return [dict(role='system',content=read(t,'G0')+'\n'+SYS),dict(role='user',content=enc(f))]
    for row in t.db.execute('select payload from steps order by k desc'):
        recent.insert(0,json.loads(row[0]))
        if len(pack(build(),tools_for(h)))>LIMIT:
            recent.pop(0)
            if not recent:return None
            break
    return build()


def segment(p,request,n=8,*,budget=125000000):
    t=Store(p)
    msgs=[]
    try:
        for _ in range(n):
            g,h=t.load('core')
            k=h['k']
            if h['status']!='awake' or k>=8:return
            tools=tools_for(h)
            reset=not msgs or len(pack(msgs,tools))>LIMIT
            if reset:msgs=cold(t,h)
            if not msgs or len(pack(msgs,tools))>LIMIT:
                h['status']='oversize';t.save('core',g,h);return
            data=pack(msgs,tools)
            cap=reserve(data)+1024*8000+4096*2000
            if h['spent']+cap>budget:
                h['status']='budget';t.save('core',g,h);return
            h.update(status='pending',spent=h['spent']+cap)
            t.save('core',g,h)
            res=request(data)
            if not res:
                h['status']='unknown';t.save('core',g+1,h);return
            bill=cost(res,1536)
            if res['model']!=MODEL or bill['estimated_nano_cny']>cap:raise ValueError('usage')
            h['spent']+=bill['estimated_nano_cny']-cap
            c,=res['choices']
            msg=c['message'];calls=msg.get('tool_calls') or []
            if msg['role']!='assistant' or c['finish_reason']!=('tool_calls' if calls else 'stop'):
                h['status']='incomplete';t.save('core',g+1,h);return
            text=msg.get('content') or ''
            with t.transaction():
                seen=set(h['seen'])
                actions=execute(t,calls,seen,allow_rest=h.get('allow_rest',True),
                                nop=h.get('nop',False),timed=h.get('timed',False))
                rs=[receipt(c['id'],a) for c,a in zip(calls,actions)]
                hints=[dict(address=x,cue=w) for x,w in links(t,actions,[text])]
                group=dict(step=k,register=text,receipts=rs,incidental=hints)
                t.db.execute('insert into steps values(?,?)',(k,enc(group)))
                t.db.execute('create table if not exists usage(k integer primary key, info text)')
                t.db.execute('insert into usage values(?,?)',(k,enc(dict(size=len(data),cold=reset,
                    carried=sum(bool(m.get('reasoning_content')) for m in msgs),bill=bill))))
                rest=next((a for a in actions if a[0]=='rest'),None)
                h.pop('woke',None)
                if rest and h.get('timed'):
                    h.update(wake_at=h.get('clock',0)+rest[1],delay=rest[1])
                h.update(k=k+1,status='rest' if rest else 'awake',seen=sorted(seen),cue=[])
                t.save('core',g+1,h)
            if h['status']=='rest':return
            msgs.append(msg)
            for j,r in enumerate(rs):
                payload=dict(receipt=r)
                if j==len(rs)-1:payload['incidental']=hints
                msgs.append(dict(role='tool',tool_call_id=r['id'],content=enc(payload)))
            if not calls:
                msgs.append(dict(role='user',content=enc(dict(body=dict(incidental=hints),world=dict(events=[])))))
    finally:t.db.close()


def alarm(p,now):
    # Only a persisted, already agreed deadline may change rest into awake.
    t=Store(p)
    try:
        with t.transaction():
            g,h=t.load('core')
            if h['status']!='rest' or h.get('wake_at') is None or now<h['wake_at']:return False
            if h.get('timed'):h.update(clock=h['wake_at'],woke=h.pop('delay'))
            h.update(status='awake',wake_at=None)
            t.save('core',g,h)
            return True
    finally:t.db.close()
