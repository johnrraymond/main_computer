/* Build-time optical source for the TNG holographic mouse atlas.
 * Derived from the approved unified twiddle; not loaded by applications.
 * Each of 33 perspective channels uses four quantized split-beam exposures.
 */
() => {
  const N=256, M=N*N, TAU=2*Math.PI, SCALE=.43;
  const cfg={size:64,brightness:.35,gamma:.72,color:[255,208,105],maxAngle:80};
  const geometry=[], views=new Map();
  const clamp=(x,a,b)=>Math.min(b,Math.max(a,x));
  const ell=(x,y,z,rx,ry,rz,a)=>geometry.push({x,y,z,rx,ry,rz,a});
  const sphere=(x,y,z,r,a)=>ell(x,y,z,r,r,r,a);
  // Quadruped in world space: +z is forward, +y is up. A low body,
  // extended muzzle, ears and forward/lateral eyes read from above as well
  // as in profile. The virtual camera elevates toward the north approach.
  ell(0,.02,-.15,.32,.24,.49,.76);
  ell(0,.035,.23,.255,.205,.32,.84);
  ell(0,.12,.43,.225,.205,.27,.91);
  ell(0,.045,.64,.145,.12,.205,.95);
  ell(0,.06,.815,.065,.052,.048,.28);
  sphere(-.016,.084,.845,.018,.99);
  for(const s of [-1,1]){
    ell(s*.205,.30,.32,.145,.175,.082,.78);
    ell(s*.205,.32,.37,.103,.122,.041,.96);
    ell(s*.182,.19,.56,.073,.081,.081,.22);
    sphere(s*.218,.213,.592,.021,1);
    ell(s*.226,-.10,-.31,.135,.15,.19,.76);
    ell(s*.237,-.205,-.18,.105,.055,.15,.87);
    ell(s*.184,-.10,.30,.077,.14,.105,.84);
    ell(s*.19,-.205,.38,.077,.05,.125,.93);
    for(let w=-1;w<=1;w++) for(let i=0;i<=16;i++){
      const t=i/16; sphere(s*(.095+.26*t),.07+w*.024+w*.055*t,.68-.11*t,.008,.85);
    }
  }
  for(let i=0;i<=64;i++){
    const t=i/64; sphere(.22*Math.sin(t*Math.PI*1.35),-.055+.065*t,-.50-.55*t,.043-.03*t,.81);
  }
  function render(angle){
    const r=angle*Math.PI/180,c=Math.cos(r),s=Math.sin(r),scale=N*SCALE;
    // Elevate from a three-quarter side view to a dorsal center view.
    const pitch=(35+35*Math.cos(r))*Math.PI/180,cp=Math.cos(pitch),sp=Math.sin(pitch);
    // Rows of orthonormal world-to-camera matrix: right, up, toward viewer.
    const R=[[c,0,s],[sp*s,cp,-sp*c],[-cp*s,sp,cp*c]];
    const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
    const im=new Float64Array(M),depth=new Float64Array(M);depth.fill(-Infinity);
    for(const g of geometry){
      const pos=[g.x,g.y,g.z],p=R.map(v=>dot(v,pos));
      const radii=[g.rx,g.ry,g.rz],sq=radii.map(v=>v*v),inv=sq.map(v=>1/v);
      const Q=R.map(a=>R.map(b=>a.reduce((sum,v,k)=>sum+v*b[k]*inv[k],0)));
      const ext=R.map(a=>Math.sqrt(a.reduce((sum,v,k)=>sum+v*v*sq[k],0)));
      for(let y=clamp(Math.floor(N/2-(p[1]+ext[1])*scale),0,N-1);y<=clamp(Math.ceil(N/2-(p[1]-ext[1])*scale),0,N-1);y++){
        const v=(N/2-y)/scale-p[1];
        for(let x=clamp(Math.floor(N/2+(p[0]-ext[0])*scale),0,N-1);x<=clamp(Math.ceil(N/2+(p[0]+ext[0])*scale),0,N-1);x++){
          const u=(x-N/2)/scale-p[0],A=Q[2][2],B=Q[0][2]*u+Q[1][2]*v;
          const C=Q[0][0]*u*u+2*Q[0][1]*u*v+Q[1][1]*v*v-1;
          const disc=B*B-A*C;if(disc<0)continue;
          const d=(-B+Math.sqrt(disc))/A,k=y*N+x;if(p[2]+d<=depth[k])continue;depth[k]=p[2]+d;
          const normal=Q.map(row=>dot(row,[u,v,d])),l=Math.hypot(...normal);
          const [X,Y,Z]=normal.map(v=>v/l);
          im[k]=clamp(g.a*(.36+.64*Math.max(0,-.35*X+.50*Y+.79*Z))+.19*(1-Math.max(0,Z))**2,0,1);
        }
      }
    }
    return im;
  }
  const rev=Uint16Array.from({length:N},(_,i)=>{let j=0;for(let b=1;b<N;b*=2){j=j*2+(i&1);i>>=1;}return j;});
  const co=Float64Array.from({length:N},(_,i)=>Math.cos(TAU*i/N));
  const si=Float64Array.from({length:N},(_,i)=>Math.sin(TAU*i/N));
  function fft(a,inv=false){
    for(let axis=0;axis<2;axis++)for(let line=0;line<N;line++){
      const stride=axis?N:1,base=axis?line:line*N;
      for(let j=0;j<N;j++){const k=rev[j];if(k<=j)continue;const p=2*(base+j*stride),q=2*(base+k*stride);let t=a[p];a[p]=a[q];a[q]=t;t=a[p+1];a[p+1]=a[q+1];a[q+1]=t;}
      for(let len=2;len<=N;len*=2)for(let j=0;j<N;j+=len)for(let k=0;k<len/2;k++){
        const p=2*(base+(j+k)*stride),q=p+len*stride,w=k*N/len,c=co[w],s=si[w]*(inv?1:-1);
        const r=a[q]*c-a[q+1]*s,i=a[q]*s+a[q+1]*c;
        a[q]=a[p]-r;a[q+1]=a[p+1]-i;a[p]+=r;a[p+1]+=i;
      }
    }
    if(inv)for(let i=0;i<a.length;i++)a[i]/=M;
  }
  function rotate(a,p,t,g=1){const c=Math.cos(t)*g,s=Math.sin(t)*g,r=a[p],i=a[p+1];a[p]=r*c-i*s;a[p+1]=r*s+i*c;}
  function propagate(a,dir,aperture=false){
    fft(a);for(let y=0;y<N;y++)for(let x=0;x<N;x++){
      const fx=x<N/2?x:x-N,fy=y<N/2?y:y-N;
      const g=aperture?.5-.5*Math.cos(Math.PI*clamp((62-Math.hypot(fx,fy))/12,0,1)):1;
      rotate(a,2*(y*N+x),dir*Math.PI*(fx*fx+fy*fy)/N,g);
    }fft(a,true);
  }
  function record(im){
    const o=new Float64Array(2*M);for(let i=0;i<M;i++)o[2*i]=Math.sqrt(im[i]);propagate(o,-1,true);
    let peak=0;for(let i=0;i<M;i++)peak=Math.max(peak,Math.hypot(o[2*i],o[2*i+1]));
    const norm=(peak+1)**2,plates=Array.from({length:4},()=>new Uint16Array(M));
    for(let i=0;i<M;i++)for(let k=0;k<4;k++){
      const t=TAU*37*(i%N)/N+k*Math.PI/2,r=o[2*i]+Math.cos(t),j=o[2*i+1]+Math.sin(t);
      plates[k][i]=Math.round(4095*(r*r+j*j)/norm);
    }return {plates,norm};
  }
  function replay({plates:p,norm}){
    const a=new Float64Array(2*M),f=norm/(4095*4);
    for(let i=0;i<M;i++){
      a[2*i]=(p[0][i]-p[2][i])*f;a[2*i+1]=(p[1][i]-p[3][i])*f;
      rotate(a,2*i,TAU*37*(i%N)/N);
    }propagate(a,1);
    return Float32Array.from({length:M},(_,i)=>a[2*i]**2+a[2*i+1]**2);
  }
  // Record and replay every angle once; never run FFT or PNG encoding in paint().
  const raster=document.createElement('canvas');raster.width=raster.height=N;
  const ctx=raster.getContext('2d'),pixels=ctx.createImageData(N,N);
  const small=document.createElement('canvas');small.width=small.height=64;
  const sc=small.getContext('2d');sc.imageSmoothingQuality='high';
  function encode(view){
    for(let i=0;i<M;i++){
      const q=clamp(view.intensity[i],0,1),a=clamp(q**cfg.gamma*cfg.brightness,0,1),l=.30+.70*Math.sqrt(q),p=4*i;
      for(let k=0;k<3;k++)pixels.data[p+k]=cfg.color[k]*l;
      pixels.data[p+3]=a<.015?0:Math.round(255*a);
    }
    ctx.putImageData(pixels,0,0);sc.clearRect(0,0,64,64);sc.drawImage(raster,0,0,64,64);
    view.url=small.toDataURL('image/png');
  }
  for(let a=-80;a<=80;a+=5){const view={intensity:replay(record(render(a)))};encode(view);views.set(a,view);}
  return [...views.values()].map(view => view.url);
}
