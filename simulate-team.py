"""Simulate the real client with in-memory workers, no network or inference."""
import os,threading,tempfile
from pathlib import Path
import advisors as a
import studio
def main():
    events=[]
    barrier=threading.Barrier(2,timeout=4)
    def fake(role,path,body,timeout):
        events.append(role)
        barrier.wait()
        return {'choices':[{'message':{'content':'Suggestion from '+role}}]}
    with tempfile.TemporaryDirectory() as d:
        a.e.STATE=Path(d)
        a.request=fake
        roles=['review','coder','scout']
        plan='Plan\nCALL coder implementation\nCALL coder duplicate\nCALL invalid anything\nCALL review edge cases\nCALL scout excess'
        def run():return a.gather(plan,roles,'fix race','file excerpt',lambda *args:None)
        result=run()
        assert 'Suggestion from coder' in result and 'Suggestion from review' in result
        assert run()==result and sorted(events)==['coder','review']
        a.request=lambda *args: (_ for _ in ()).throw(OSError('offline'))
        assert a.gather(plan,roles,'different','changed',lambda *args:None)==plan
        assert not a.proposals('CALL http://outside invalid',roles)
        print('Simulated concurrent calls, role limit, duplicate suppression, repeat reuse and offline fallback passed.')
if __name__=='__main__':main()
