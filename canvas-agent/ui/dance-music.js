import { arrangement } from "./afterglow-score.js";
import { danceDuration } from "./afterglow.js";

// Positions in a four-beat bar. Chord indexes select compatible root/voicing
// pairs from Afterglow, so the generated lead follows each new progression.
const grooves = {
  "four-on-the-floor": {
    kick:[0,1,2,3], snare:[1,3], chords:[0,1,2,3], stabs:[.5,1.5,2.5,3.5],
    bass:[[0,0,.22],[.5,12,.19],[1.5,0,.22],[2.5,12,.2],[3.5,7,.18]],
    lead:[.5,1,1.5,2.5,3.5], swing:0,
  },
  breakbeat: {
    kick:[0,.75,1.75,2.5], snare:[1,3], chords:[0,3,1,2], stabs:[0,.75,2.5],
    bass:[[0,0,.26],[.75,7,.11],[1.75,0,.18],[2.5,12,.12],[3.25,7,.14]],
    lead:[0,.75,1.75,2.5,3.25], swing:.023,
  },
  "half-time": {
    kick:[0,1.5,3.25], snare:[2], chords:[1,3,0,0], stabs:[0,2.75],
    bass:[[0,0,.55],[1.5,7,.28],[2.75,12,.14],[3.25,0,.22]],
    lead:[0,1,1.5,2.75,3.25], swing:0,
  },
  shuffle: {
    kick:[0,1.66,2,3.66], snare:[1,3], chords:[2,0,3,1], stabs:[.66,1,2.66,3],
    bass:[[0,0,.22],[.66,7,.12],[1,12,.19],[2,0,.23],[2.66,7,.12],[3,12,.18]],
    lead:[0,.66,1.66,2,3.66], swing:.083,
  },
};

// Original backing track. Render once, then seek in the same timebase
// as the dancer, including after a pause or a jump on the timeline.
export function score(remix) {
  const TAU=Math.PI*2, beat=60/(remix?.bpm ?? arrangement.bpm);
  const duration=danceDuration(remix)/1000;
  const rate=32000, buffer=new AudioBuffer({numberOfChannels:1, length:Math.round(duration*rate), sampleRate:rate});
  const pcm=buffer.getChannelData(0);
  const hz=n=>440*2**((n+(remix?.transpose ?? 0)-69)/12);
  function note(at,len,gain,voice,attack=.004,release=.04) {
    const start=Math.round(at*beat*rate), end=Math.min(start+Math.round(len*rate),pcm.length);
    for(let i=start;i<end;i++) {
      const t=(i-start)/rate,env=Math.min(1,t/attack,(end-i)/(rate*release));
      pcm[i]+=gain*env*voice(t);
    }
  }
  let seed=1319, previous=0;
  function noise() {
    seed=(Math.imul(seed,1664525)+1013904223)>>>0;
    const n=seed/2147483648-1,high=n-previous;
    previous=n;
    return high;
  }
  const {roots:root,chords,hooks,hookBeats,bass,breakBars}=arrangement;
  const tone=remix?.tone;
  const groove=grooves[remix?.groove];
  const lead=remix && Array.from(remix.melody,Number);
  for(let i=0;i<16;i++) {
    const b=4*i, j=groove ? groove.chords[i%4] : i%4;
    const phrase=remix?.order?.[Math.floor(i/2)];
    const thin=phrase ? i%2===0 && (phrase==="3" || phrase==="5") : breakBars.includes(i);
    const accent=Number(remix?.accents[Math.floor(i/2)] ?? 0);
    const offset=(accent%4)/4;
    const kicks=thin ? [0,2] : groove?.kick ?? [0,1,2,3];
    for(const dt of kicks) if(b+dt<=62) {
      note(b+dt,.36,.57,t=>Math.sin(TAU*(49*t+2.25*(1-Math.exp(-t*53))))*Math.exp(-t*11),.001);
    }
    for(let k=0;k<4;k++) {
      if (b+k>62) break;
      if(remix && k===accent%4 && b+k<62) {
        note(b+k+offset,.09,.095,t=>noise()*Math.exp(-t*37),.001);
      }
      if((groove?.snare ?? [1,3]).includes(k)) note(b+k,.215,.19,t=>(noise()*.8+Math.sin(TAU*184*t)*Math.exp(-t*29))*Math.exp(-t*19),.001);
      if(b+k<62) for(let m=0;m<4;m++) {
        if(remix?.groove==="half-time" && m%2 && k!==3) continue;
        const len=m===2?.14:.045;
        note(b+k+m*.25+(m%2 ? groove?.swing ?? .026 : 0),len,[.027,.016,.065,.019][m],t=>noise()*Math.exp(-t*4/len),.001,.01);
      }
    }
    for(const [dt,n,len] of groove?.bass ?? bass) {
      if ((thin&&dt%1) || b+dt>62) continue;
      const f=hz(root[j]+n+(remix && accent>=4 && dt===2.75 ? 5 : 0));
      note(b+dt,len,.24,t=>(Math.sin(TAU*f*t)+.3*Math.sin(TAU*2*f*t))*Math.exp(-t*3));
    }
    for(const dt of (i===15?[0,2]:thin?[0]:groove?.stabs ?? [.5,1.74,3])) for(const n of chords[j]){
      const f=hz(n), len=i===15&&dt===2?.93:thin?1.35:.43;
      note(b+dt,len,.048,t=>(Math.cos(TAU*f*t)+.45*Math.cos(TAU*(f+1.7)*t))*Math.exp(-t*2.4/len),.012,.1);
    }
    if((!remix && i<2) || thin) continue;
    // The model writes the lead. Alternate it with a phrase-specific answer.
    const hook=!lead ? hooks[i%2] : !(i%2) ? lead :
      lead.map((_,k)=>lead[(k+1+accent%4)%lead.length]);
    hook.forEach((degree,k)=>{
      const at=b+(groove?.lead ?? hookBeats)[k], f=hz(chords[j][degree]+(degree===3?0:12));
      if(at>=62) return;
      const bell=t=>{
        const a=TAU*f*t;
        if(tone==="house") return (Math.sin(a)+.4*Math.sin(2*a)+.2*Math.sin(3*a))*Math.exp(-t*7);
        if(tone==="funk") return Math.sin(a+1.9*Math.sin(2*a)*Math.exp(-t*12))*Math.exp(-t*13);
        return Math.sin(a+.75*Math.sin(2*a)*Math.exp(-t*15))*Math.exp(-t*9);
      };
      note(at,.44,.072,bell);note(at+.75,.45,.022,bell);
    });
  }
  for(let i=0;i<pcm.length;i++) pcm[i]=.86*Math.tanh(pcm[i]*1.12);
  return buffer;
}
