'use strict';

// Single-button corridor: infer direction from our own taps, watch the
// silhouette of the pursuer, and reverse only when ordinary contact is near.
module.exports = function corridor({n,width,height,rgba,prev}) {
  let px=0, pc=0, red=0, rc=0, blue=0, bc=0;
  for (let y=Math.floor(.53*height); y<Math.floor(.68*height); y++) {
    for (let x=0; x<width; x++) {
      const i=4*(width*y+x), r=rgba[i], g=rgba[i+1], b=rgba[i+2];
      if (r<110 && g>136 && b<126) {px+=x; pc++;}
      if (r>195 && g<62 && b<132) {red+=x; rc++;}
      if (b>155 && r<90 && g<120) {blue+=x; bc++;}
    }
  }
  let dir = prev.dir || 1, down = false;
  const x = pc ? px/pc : prev.x;
  const pace = 1+n/3600;
  const danger = rc>=5, edible=bc>=5;
  if (pc>=3 && !prev.down) {
    if (danger) {
      const gap = (red/rc-x)*dir;
      // Keep room for a full escape to the opposite edge. The pursuer
      // gains about one extra pixel for each ten pixels of running away.
      const escapeDistance = dir>0 ? x+4 : width+4-x;
      down = gap>0 && gap < 7.5+1.9*pace+.115*escapeDistance;
    } else if (edible) {
      const gap = (blue/bc-x)*dir;
      if (gap < -6 && gap > -28) down=true;
    }
  }
  if (down) dir=-dir;
  return {x:.5,y:.5,down,mem:{x,dir,down}};
};
