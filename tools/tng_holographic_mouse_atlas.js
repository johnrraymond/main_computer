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
  ell(0,-.23,-.12,.32,.39,.38,.64); ell(0,-.24,.12,.23,.30,.21,.91);
  ell(0,.17,.15,.32,.30,.30,.79); ell(0,.08,.44,.21,.16,.24,.94);
  ell(0,.11,.67,.072,.065,.055,.23); sphere(-.018,.135,.711,.021,.99);
  for(const s of [-1,1]){
    ell(s*.285,.445,.06,.18,.205,.075,.75); ell(s*.285,.445,.116,.125,.15,.032,.98);
    ell(s*.185,.235,.367,.10,.115,.075,.98); ell(s*.185,.235,.426,.055,.071,.034,.04);
    sphere(s*.185-.016,.264,.451,.022,1);
    ell(s*.235,-.42,-.025,.16,.19,.19,.74); ell(s*.215,-.595,.13,.135,.075,.23,.88);
    ell(s*.23,-.155,.22,.095,.175,.105,.84); ell(s*.20,-.29,.30,.09,.075,.095,.97);
    for(let w=-1;w<=1;w++) for(let i=0;i<=16;i++){
      const t=i/16; sphere(s*(.135+.35*t),.065+w*.025+w*.095*t,.51-.09*t,.009,.85);
    }
  }
  for(let i=0;i<=64;i++){
    const t=i/64; sphere(.52*Math.sin(t*Math.PI*.88),-.43+.43*t*t,-.38-.44*t+.15*Math.sin(t*Math.PI),.048-.033*t,.84);
  }
  function render(angle){
    const r=angle*Math.PI/180,c=Math.cos(r),s=Math.sin(r),scale=N*SCALE;
    const im=new Float64Array(M),depth=new Float64Array(M);depth.fill(-Infinity);
    for(const g of geometry){
      const px=c*g.x+s*g.z,pz=-s*g.x+c*g.z;
      const rx=g.rx**2,ry=g.ry**2,rz=g.rz**2;
      const extent=Math.sqrt(c*c*rx+s*s*rz),A=s*s/rx+c*c/rz;
      for(let y=clamp(Math.floor(N/2-(g.y+g.ry)*scale),0,N-1);y<=clamp(Math.ceil(N/2-(g.y-g.ry)*scale),0,N-1);y++){
        const v=(N/2-y)/scale-g.y;
        for(let x=clamp(Math.floor(N/2+(px-extent)*scale),0,N-1);x<=clamp(Math.ceil(N/2+(px+extent)*scale),0,N-1);x++){
          const u=(x-N/2)/scale-px,B=u*s*c*(1/rz-1/rx),C=u*u*(c*c/rx+s*s/rz)+v*v/ry-1;
          const disc=B*B-A*C;if(disc<0)continue;
          const d=(-B+Math.sqrt(disc))/A,p=y*N+x;if(pz+d<=depth[p])continue;depth[p]=pz+d;
          const nx=(c*u-s*d)/rx,ny=v/ry,nz=(s*u+c*d)/rz,l=Math.hypot(nx,ny,nz);
          const X=(c*nx+s*nz)/l,Y=ny/l,Z=(-s*nx+c*nz)/l;
          im[p]=clamp(g.a*(.36+.64*Math.max(0,-.35*X+.50*Y+.79*Z))+.19*(1-Math.max(0,Z))**2,0,1);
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
