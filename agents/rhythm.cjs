'use strict';

// The first 43 policies retain the original benchmark's action sequences.
// Higher policy numbers encode reproducible tap timing, drags and tracking.
module.exports = function rhythm({ n, policy: k, width, height, rgba, prev }) {
  let x = .5, y = .5, down, mem = prev;
  if (k === 0) {
    down = n % 26 >= 5 && n % 26 < 11;
    x += .32 * Math.sin(n * .042);
    y += .25 * Math.cos(n * .05);
  } else if (k === 1) {
    down = n % 62 > 10 && n % 62 < 52;
    x += .43 * Math.sin(n * .027);
    y = .55 + .28 * Math.sin(n * .061);
  } else if (k === 2) {
    down = n % 14 === 4 || n % 14 === 5;
    x += .37 * Math.cos(n * .065);
    y = .43 + .3 * Math.cos(n * .037);
  } else if (k < 23) {
    const interval = [9,16,22,30,40,58,84,110,168,220][(k-3)%10];
    const q = (k-3)%5, delay = (k-3)*8;
    const phase = (n-delay)%interval;
    down = n >= delay && phase > 1 && phase < Math.max(3, Math.round(interval*(k<13 ? .15 : .55)));
    x += (.09+.16*(k%3))*Math.sin(n*.013*(q+1)+k);
    y += .4*Math.cos(n*.016*(1+k%3)+1.7*k);
  } else if (k < 43) {
    const j = k-23, period = [4,6,10,14,18,20,25,32,39,47][j%10];
    const duty = j < 10 ? .5 : [.25,.72,.62,.36,.82,.2,.55,.08,.7,.48][j%10];
    down = (n+(j%3===0 ? 0 : Math.floor(period*.55)))%period < Math.max(1,Math.floor(period*duty));
    x += .36*Math.sin(n*.009*(1+j%7));
    y += .38*Math.cos(n*.017*(1+j%4));
  } else {
    let seed = (k*65537)>>>0;
    const random = () => ((seed = (Math.imul(seed,1664525)+1013904223)>>>0) / 4294967296);
    const period = 3 + Math.floor(random()**2*102);
    const duty = .04 + random()*.9, phase = Math.floor(random()*period);
    down = (n+phase)%period < Math.ceil(period*duty);
    x += .44*Math.sin(n*(.006+random()*.095)+random()*6.28);
    y += .41*Math.cos(n*(.008+random()*.069)+random()*6.28);
    if (rgba) {
      // Steer towards bright objects, or away from red hazards. Skip the HUD.
      const mode = k%3;
      let sx = 0, sy = 0, total = 0;
      for (let j=Math.floor(height*.11); j<height; j+=2) {
        for (let i=0; i<width; i+=2) {
          const p = 4*(j*width+i), r = rgba[p], g = rgba[p+1], b = rgba[p+2];
          const weight = mode === 1 ? Math.min(r,g)-b-72 : r-Math.max(g,b)-68;
          if (weight < 1) continue;
          sx += i*weight; sy += j*weight; total += weight;
        }
      }
      if (total) {
        const tx = sx/(total*width), ty = sy/(total*height);
        const dir = mode === 1 ? 1 : -1.35;
        const target = v => Math.max(.06,Math.min(.94,.5+dir*(v-.5)));
        x = .66*(prev.x ?? .5)+.34*target(tx);
        y = .66*(prev.y ?? .5)+.34*target(ty);
        if ((k%5)===0) down = x > .5;
      }
      mem = {x,y};
    }
  }
  return { x, y, down, mem };
};
