"""Payload estimate for the optional C receiver policy. No device access."""
import argparse
import json

LUT=1620
QUERY_REPLY=60
COMPLETION=32

def estimate(policy='adaptive',scenario='stable',sessions=6,repeats=13):
    if policy not in ('off','observe','reserve','adaptive'):
        raise ValueError('Unknown policy')
    if scenario not in ('stable','every-loss','once','alternating','cpu-stale'):
        raise ValueError('Unknown scenario')
    if type(sessions) is not int or not 1<=sessions<=1000:
        raise ValueError('sessions must be between 1 and 1000')
    if type(repeats) is not int or not 0<=repeats<=10000:
        raise ValueError('repeats must be between 0 and 10000')
    # Same hypothetical session is repeated independently. The test
    # validation compares one session to executed C and CP upload counts.
    current=[False]*4
    seen=[False]*4
    misses=[0]*4
    full=queries=samples=held=0
    for i,ch in enumerate([0,1,2,3]+[3]*repeats):
        repeat=i>=4
        lost=repeat and (scenario in ('every-loss','cpu-stale') or
            (scenario=='once' and i==8) or (scenario=='alternating' and i%2==0))
        if lost:current[ch]=False
        monitor=policy!='off' and (policy!='adaptive' or (seen[ch] and misses[ch]<2))
        seen[ch]=True
        if not monitor:
            full+=1
            current[ch]=False
            continue
        queries+=1
        if policy!='observe' and current[ch]:
            held+=1
            misses[ch]=0
        else:
            full+=1
            samples+=1
            misses[ch]=min(2,misses[ch]+1)
            current[ch]=True
    full*=sessions
    queries*=sessions
    samples*=sessions
    held*=sessions
    uses=(4+repeats)*sessions
    write=full*LUT
    readback=samples*LUT
    requests=queries*QUERY_REPLY
    done=samples*COMPLETION
    total=write+readback+requests+done
    return dict(schema='a7cr-receiver-budget-1',policy=policy,scenario=scenario,
        sessions=sessions,repeats=repeats,uses=uses,uploads=full,holds=held,
        query_count=queries,completion_count=samples,readback_count=samples,
        write_bytes=write,readback_bytes=readback,query_reply_bytes=requests,
        completion_bytes=done,total_bytes=total,baseline_bytes=uses*LUT,
        saved_bytes=uses*LUT-total,saves_bytes=total<uses*LUT,
        input_kind='hypothetical_workload',camera_io=False,
        hardware_ack_verified=False,skip_authorized=False,device_enabled=False)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--policy',choices=('off','observe','reserve','adaptive'),default='adaptive')
    p.add_argument('--scenario',choices=('stable','every-loss','once','alternating','cpu-stale'),default='stable')
    p.add_argument('--sessions',type=int,default=6)
    p.add_argument('--repeats',type=int,default=13)
    args=p.parse_args(argv)
    try:
        result=estimate(args.policy,args.scenario,args.sessions,args.repeats)
    except ValueError as e:
        print(json.dumps(dict(error=str(e),skip_authorized=False)))
        return 2
    print(json.dumps(result,sort_keys=True))
    return 0

if __name__=='__main__':
    raise SystemExit(main())

