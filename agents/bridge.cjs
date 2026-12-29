'use strict';

// Locate the cyan hinge and the red landing area. Wait for the scene to
// settle, then hold until the projected tip reaches the landing midpoint.
module.exports = function bridge({n,width,height,rgba,prev}) {
  const action = (down,mem) => ({x:.5,y:.5,down,mem});
  if (n<prev.release) return action(true,prev);
  if (n<34 || n<prev.waitUntil) return action(false,prev);

  let left=width, right=-1, top=height, cx=0, cy=0, count=0;
  for (let y=Math.floor(.2*height); y<height; y++) {
    for (let x=0; x<width; x++) {
      const i=4*(y*width+x), r=rgba[i], g=rgba[i+1], b=rgba[i+2];
      if (r>195 && g<70 && b<150) {
        left=Math.min(left,x);
        right=Math.max(right,x);
        top=Math.min(top,y);
      } else if (r<56 && g>120 && b>200) {
        cx+=x;
        cy+=y;
        count++;
      }
    }
  }
  if (count<4 || count>10 || right<=left) return action(false,{});
  const anchorX=cx/count+.5, anchorY=cy/count+.5;
  const stable = left===prev.left && top===prev.top && anchorX===prev.anchorX ? prev.stable+1 : 0;
  if (stable<3) return action(false,{left,top,anchorX,stable});
  const span=Math.hypot((left+right+1)/2-anchorX,top+.5-anchorY);
  const release=n+Math.round(2*span);
  return action(true,{release,waitUntil:release+10});
};
