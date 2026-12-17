#!/usr/bin/env python3
"""Dry electromechanical Foley. No samples, reverb or monitor recording.

The oscillator bank describes a common steel frame with different exciters.
Looped bearings and hiss use a periodic spectrum with integral cycle counts.
FFmpeg measures the *decoded deliverables* as well as the mastering pass.
"""
import argparse
import json
import math
from pathlib import Path
import subprocess
import wave

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
RATE=48000
TAU=math.tau
NAMES=['play_solenoid','stop_brake','button_click','toggle_snap','rew_whine_loop',
       'knob_detent','tape_hiss_bed']
LOOPS={'rew_whine_loop','tape_hiss_bed'}

def design(name,seed):
    rng=np.random.default_rng(197700+seed)
    duration=2.4 if name in LOOPS else .65
    t=np.arange(round(RATE*duration))/RATE
    track=np.zeros((len(t),2))
    def mix(x,gain=1,pan=0):
        track[:,0]+=x*gain*math.sqrt(1-pan)
        track[:,1]+=x*gain*math.sqrt(1+pan)
    def foil(lo,hi):
        # The impulse response is zero phase and periodic for the loop.
        f=np.fft.rfftfreq(len(t),1/RATE)
        a=np.fft.rfft(rng.standard_normal(len(t)))
        a*=1/np.sqrt((1+(lo/np.maximum(.1,f))**6)*(1+(f/hi)**8))
        a[0]=0
        out=np.fft.irfft(a,n=len(t))
        return out/out.std()
    def hit(start,gain,freq,decay,bite=1,pan=0):
        u=np.maximum(0,t-start)
        body=np.zeros_like(u)
        # Inharmonic plate modes, pitch sag under the plunger and a soft
        # impact ramp. Each seating has its own contact jitter.
        for ratio,amp,tau in [(1,.86,1),(1.67,.56,.63),(2.24,.25,.71),
                              (4.71,.26,.56),(7.62,.15,.37),(10.8,.07,.25)]:
            f=ratio*freq*rng.uniform(.982,1.018)
            if f>15000:continue
            phase=TAU*f*(u+.00042*(1-np.exp(-180*u)))
            body+=amp*np.sin(phase)*np.exp(-u/(tau*decay))
        strike=foil(980,7450)*.44*np.exp(-u/(decay*.22))
        scrape=foil(270,1720)*.22*np.exp(-u/(decay*.87))
        mix((body+bite*strike+scrape)*(1-np.exp(-u*5100)),gain,pan)
    def snap(start,gain,pitch=1):
        hit(start,gain*.57,1070*pitch,.017,1.38,.09)
        hit(start+.0034,gain,410*pitch,.028,.85,-.12)
        hit(start+.0101,gain*.38,680*pitch,.014,.58,.1)
        hit(start+.0227,gain*.13,1290*pitch,.013,1.53,-.03)
    if name=='play_solenoid':
        snap(.004,.65,.85)
        u=np.maximum(0,t-.024)
        mix((np.sin(100*TAU*u)+.46*np.sin(200*TAU*u))*
            (1-np.exp(-170*u))*np.exp(-u*25),.23)
        hit(.048,1.12,167,.048,.94)
        hit(.052,.68,318,.043,.81,.1)
        hit(.079,.33,654,.055,1.41,-.14)
        hit(.114,.14,263,.023)
    elif name=='stop_brake':
        snap(.004,.48,.71)
        u=np.maximum(0,t-.013)
        friction=(foil(187,1980)*.44+foil(2480,6220)*.1)
        mix(friction*(1-np.exp(-u*104))*np.exp(-u*10),.7)
        mix(np.sin(TAU*(265*u-331*u*u+175*u**3))*(1-np.exp(-u*47))*np.exp(-u*17),.31)
        hit(.027,.94,138,.064,1.2)
        hit(.078,.62,221,.053,.6)
        hit(.159,.21,496,.021,.74,.07)
        hit(.176,.14,235,.024,1.2,-.1)
    elif name=='button_click':
        snap(.004,.93,.97)
        hit(.030,.32,294,.031,.58)
        hit(.069,.26,732,.016,1.16,-.1)
    elif name=='toggle_snap':
        hit(.004,.26,533,.021,.62,.12)
        snap(.020,.82,1.34)
        hit(.028,.6,283,.019,.8)
        snap(.047,.45,1.21)
        hit(.079,.23,360,.022,.63,-.12)
    elif name=='knob_detent':
        hit(.003,.83,743,.017,.73)
        hit(.007,.65,1517,.014,1.1,.06)
        hit(.013,.36,413,.019,.59,-.08)
        hit(.021,.23,819,.011,.64)
    elif name=='rew_whine_loop':
        # Two differently loaded motors and a wide, quiet bearing rub.
        p=TAU*t/duration
        for cycles,amp,pan in [(221,.13,-.03),(439,.2,-.12),(767,.29,.09),
                               (1043,.44,-.25),(1167,.38,.24),(1546,.15,-.05),
                               (2090,.1,-.2),(3131,.047,.17)]:
            mix(np.sin(p*cycles+.78*np.sin(3*p)+.26*np.sin(7*p+pan))*
                (1+.08*np.cos(9*p+.3)),amp,pan)
        mix(foil(120,1830)*(.29+.032*np.sin(7*p)),1,-.13)
        mix(foil(620,6470),.14,.17)
        mix(foil(780,3780),.074,-.16)
    else:
        mix(foil(490,10400),.58,.03)
        mix(foil(810,8300),.47,-.82)
        mix(foil(800,7820),.47,.82)
    # Remove DC, band-limit, and retain a physically dry tail.
    track-=track.mean(axis=0)
    hz=np.fft.rfftfreq(len(t),1/RATE)
    filt=1/np.sqrt((1+(48/np.maximum(.1,hz))**6)*(1+(hz/13800)**14))
    track=np.fft.irfft(np.fft.rfft(track,axis=0)*filt[:,None],n=len(t),axis=0)
    if name not in LOOPS:
        track*=np.clip(t/.002,0,1)[:,None]
        track*=np.clip((duration-t-.034)/.166,0,1)[:,None]
        track[:32]=0
    else:
        # Move the seam to a low-energy band-limited crossing without
        # changing samples or applying a periodic volume dip.
        speed=np.roll(track,1,axis=0)-track
        cost=np.sum(track**2+speed**2*4+(speed-np.roll(speed,1,axis=0))**2,axis=1)
        track=np.roll(track,-int(np.argmin(cost)),axis=0)
    return track/np.max(np.abs(track))

def ebu(x):
    if isinstance(x,Path):
        args=['-i',str(x)]
        stdin=None
    else:
        args=['-f','f32le','-ar',str(RATE),'-ac','2','-i','pipe:0']
        stdin=x.astype('<f4').tobytes()
    m=subprocess.run(['ffmpeg','-nostdin','-hide_banner','-nostats','-threads','1',
             *args,'-af','loudnorm=I=-14:TP=-1:LRA=7:print_format=json','-f','null','-'],
             input=stdin,capture_output=True,check=True)
    s=m.stderr.decode()
    d=json.loads(s[s.rindex('{'):s.rindex('}')+1])
    return float(d['input_i']),float(d['input_tp'])

def master(x):
    # Fit crest factor before the final gain. A smooth saturation transfers
    # energy into the body of short impulses. For a quiet motor, emphasize
    # existing transients. No sample hard-clipping or long release pumping.
    lo,hi=-3.5,2.5
    for _ in range(14):
        a=.5*(lo+hi)
        if a<=0:
            drive=math.exp(-a)-1
            y=np.tanh(drive*x)/math.tanh(drive) if drive else x.copy()
        else:
            y=x*(.11+.89*np.abs(x)**a)
        loudness,peak=ebu(y)
        err=peak-loudness-12.94
        if abs(err)<.025:break
        if err>0:hi=a
        else:lo=a
    level=min(-14-loudness,-1.025-peak)
    return y*10**(level/20)

def write(file,y,seed):
    rng=np.random.default_rng(seed)
    dither=(rng.random(y.shape)-rng.random(y.shape))*(y!=0)
    samples=np.rint(y*(2**23)+dither).astype('<i4')
    assert np.abs(samples).max()<2**23-1
    with wave.open(str(file),'wb') as w:
        w.setparams((2,3,RATE,0,'NONE','not compressed'))
        w.writeframes(samples.view('u1').reshape(-1,4)[:,:3].tobytes())

def verify(path):
    loud,peak=ebu(path)
    with wave.open(str(path),'rb') as w:
        assert (w.getnchannels(),w.getsampwidth(),w.getframerate())==(2,3,RATE)
        raw=np.frombuffer(w.readframes(w.getnframes()),dtype='uint8').reshape(-1,3)
        n=raw.astype('int32')@np.array([1,256,65536],dtype='int32')
        audio=(((n^(2**23))-2**23)/2**23).reshape(-1,2)
    assert np.abs(audio).max()<1
    assert abs(loud+14)<=.16 and -1.18<=peak<=-1.0, (path,loud,peak)
    report=dict(lufs=loud,dBTP=peak,frames=len(audio),rate=RATE,bits=24,channels=2)
    if path.stem in LOOPS:
        # The wrap must be no larger than the ordinary in-band slope or
        # curvature of the signal on either side of the splice.
        a=np.vstack((audio[-2:],audio[:2]))
        for i in (1,2):
            edge=np.max(abs(np.diff(a,n=i,axis=0)[1:4-i]))
            normal=np.quantile(abs(np.diff(audio,n=i,axis=0)),.95)
            assert edge<normal,(path,i,edge,normal)
            report[f'seam_difference_order_{i}']=round(float(edge),7)
    else:
        assert not np.any(audio[[0,-1]])
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--verify',action='store_true')
    args=p.parse_args()
    results={}
    for i,name in enumerate(NAMES):
        f=ROOT/'audio'/(name+'.wav')
        if not args.verify:write(f,master(design(name,i)),i)
        results[name]=verify(f)
        print(name,results[name],flush=True)
    (ROOT/'qa'/'foley.json').write_text(json.dumps(results,indent=2)+"\n")
