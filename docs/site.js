/* Generated motion data comes from build_demo.py. No fetch or server required. */
"use strict";
const $ = (s, root=document) => root.querySelector(s);
const all = (s, root=document) => [...root.querySelectorAll(s)];
const names = {rook:"Rook-12", keeper:"Harbor Keeper", crawler:"Seabed Crawler",
  reach:"Rook-12 · IK", drop:"Dock 07", bench:"Pip press"};
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
const pressed = (button, state) => button.setAttribute("aria-pressed", String(state));
function buttons(field, action) {
  const items = all("[data-"+field+"]");
  items.forEach(button => button.addEventListener("click", () => {
    items.forEach(b => pressed(b,b===button));
    action(button.dataset[field]);
  }));
}

function player(id, paint=()=>{}) {
  const fig = $("#"+id), video = $("video",fig);
  fig.insertAdjacentHTML("beforeend", `<div class="transport">
    <button class="play"><svg viewBox="0 0 20 20" aria-hidden="true"><path/></svg></button>
    <input type="range" min="0" step=".001" value="0" aria-label="Scrub clip">
    <output aria-live="off"></output>
    <select aria-label="Playback speed"><option value=".25">¼×</option><option value=".5">½×</option><option value="1" selected>1×</option><option value="1.5">1.5×</option><option value="2">2×</option></select>
  </div>`);
  const play = $(".play",fig), slider = $("input",fig), output = $("output",fig), rate = $("select",fig);
  let shot, visible=false, paused=reduced, frame=0, requestedTime=null;
  function draw(seconds) {
    const t = Math.max(0, Math.min(seconds,shot.duration));
    slider.value=t;
    slider.style.setProperty("--pct",(100*t/shot.duration)+"%");
    output.textContent=t.toFixed(2)+" / "+shot.duration.toFixed(2);
    paint(shot,t,Math.floor(t*shot.fps + 1e-5));
  }
  function animate() {
    draw(video.currentTime);
    if (!video.paused) frame=requestAnimationFrame(animate);
  }
  function icon() {
    play.setAttribute("aria-label",video.paused?"Play":"Pause");
    $("path",play).setAttribute("d",video.paused?"M4 2v16l14-8z":"M3 2h5v16H3zM12 2h5v16h-5z");
  }
  function sync() {
    if (visible && !paused) video.play().catch(icon);
    else video.pause();
  }
  function seek(time) {
    paused=true;
    video.pause();
    if (video.readyState) video.currentTime=time;
    else {
      requestedTime=time;
      video.preload="auto";
    }
    draw(time);
  }
  function load(key) {
    if (shot===shots[key]) return;
    const keepTime=paused && shot && video.readyState && id==="landing" ? video.currentTime : null;
    shot=shots[key];
    slider.max=shot.duration;
    const slate=$(".clip",fig);
    if (slate) slate.textContent=shot.clip;
    fig.dataset.shot=key;
    video.poster="demos/"+key+".webp";
    video.src="demos/"+key+(video.canPlayType('video/webm; codecs="vp9"')?".webm":".mp4");
    requestedTime=keepTime;
    if (keepTime!==null) video.preload="auto";
    video.defaultPlaybackRate=video.playbackRate=Number(rate.value);
    draw(keepTime??shot.poster);
    sync();
  }
  function toggle() {
    paused=!video.paused;
    visible=true;
    sync();
  }
  play.onclick=video.onclick=toggle;
  rate.onchange=()=>{video.defaultPlaybackRate=video.playbackRate=Number(rate.value)};
  slider.oninput=()=>seek(+slider.value);
  video.onloadedmetadata=()=>{
    if (requestedTime!==null) {
      video.currentTime=requestedTime;
      requestedTime=null;
    }
  };
  video.onplay=icon;
  video.onplaying=()=>{cancelAnimationFrame(frame);animate()};
  video.onpause=()=>{cancelAnimationFrame(frame);icon()};
  video.onseeked=()=>draw(video.currentTime);
  video.onerror=()=>{
    if (video.src.endsWith(".webm")) {
      video.src="demos/"+fig.dataset.shot+".mp4";
      sync();
    } else {
      output.textContent="Clip unavailable";
      icon();
    }
  };
  load(fig.dataset.shot);
  icon();
  new IntersectionObserver(([entry])=>{
    visible=entry.isIntersecting;
    sync();
  }).observe(fig);
  return {load,seek,video};
}

const robots=player("robots");
buttons("model", key=>{
  robots.load(key);
  robots.video.setAttribute("aria-label",names[key]+" · "+shots[key].clip);
  $("#heroDownload").href="demos/"+key+".glb";
});

const rig=$(".overlay");
const project=([x,y])=>[x*960,y*720];
const line=points=>"M"+points.map(p=>p.join(",")).join("L");
const goals=shots.reach.path.map(frame=>project(frame[3]));
$(".trace").setAttribute("d",line(goals));
$(".seam").setAttribute("d",line(shots.reach.markers.slice(0,2).map(m=>goals[Math.round(m.time*shots.reach.fps)])));
const pins=all(".pin"), links=all(".under,.bones"), goal=$(".goal");
const reach=player("reach",(shot,time,index)=>{
  const frame=shot.path[index], points=frame.slice(0,3).map(project);
  for (const link of links) link.setAttribute("d",line(points));
  pins.forEach((pin,i)=>{
    pin.setAttribute("cx",points[i][0]);
    pin.setAttribute("cy",points[i][1]);
  });
  goal.setAttribute("transform","translate("+goals[index].join(" ")+")");
  $("#height").textContent="Z "+frame[4].toFixed(3)+" m";
  for (const button of all(".ticks button")) pressed(button,Math.abs(+button.dataset.time-time)<.015);
});
$(".rig").onclick=event=>{
  rig.toggleAttribute("hidden");
  event.currentTarget.textContent=rig.hasAttribute("hidden")?"Show rig":"Hide rig";
  pressed(event.currentTarget,!rig.hasAttribute("hidden"));
};
buttons("time",s=>reach.seek(+s));

const chart=$(".graph svg"), graphInput=$(".graph input");
const heightY=value=>102-63*Math.max(0,value);
function plot(key) {
  const shot=shots[key], heights=shot.path;
  const curve=line(heights.map(([t,h])=>[t*480/shot.duration,heightY(h)]));
  chart.innerHTML=`<defs><linearGradient id="fill" x2="0" y2="1">
    <stop stop-color="#ff8b52" stop-opacity=".38"/><stop offset="1" stop-color="#ff8b52" stop-opacity=".04"/>
    </linearGradient></defs>
    <path fill="url(#fill)" d="`+curve+`L480 105H0Z"/>
    <path stroke="#ff8b52" stroke-width="2.4" fill="none" d="`+curve+`"/>
    <path id="cursor" stroke="#eceff4" stroke-dasharray="4 3"/><circle r="5" fill="#fff"/>`;
  for (const impact of shot.markers) {
    const dot=document.createElementNS(chart.namespaceURI,"circle");
    dot.setAttribute("cx",impact.time/shot.duration*480);
    dot.setAttribute("cy",102);
    dot.setAttribute("r",2.7);
    dot.setAttribute("fill","#ff8b52");
    chart.insertBefore(dot,$("#cursor"));
  }
  const first=shot.markers[0];
  $("#impact").onclick=()=>landing.seek(first.time);
  $("#impacts").textContent=shot.markers.length+" impacts · "+ first.speed_m_s.toFixed(2)+" m/s at first hit";
  $("#settle").textContent="Settles "+shot.markers.at(-1).time.toFixed(2)+" s";
  $("#physicsCode").href="demos/"+key+".motiva";
  $("#physicsGLB").href="demos/"+key+".glb";
}
plot("drop");
const landing=player("landing",(shot,time)=>{
  const x=480*time/shot.duration;
  const points=shot.path;
  const next=points.findIndex(([t])=>t>time);
  const i=next<0?points.length-1:next;
  const [t0,a]=points[i-1], [t1,b]=points[i];
  const h=Math.max(0,a+(b-a)*(time-t0)/(t1-t0));
  $("#cursor").setAttribute("d","M"+x+",0v105");
  $("circle:last-child",chart).setAttribute("cx",x);
  $("circle:last-child",chart).setAttribute("cy",heightY(h));
  $("#altitude").textContent=h.toFixed(3)+" m";
  graphInput.value=time;
});
graphInput.oninput=()=>landing.seek(+graphInput.value);
buttons("bounce",key=>{plot(key);landing.load(key)});

const descriptions={
  spin:["Wheel","°","Two full turns. The flywheel accelerates from rest and slows as the clutch releases."],
  screw:["Spindle"," mm","Each turn moves the spindle 8 mm. It seats 16 mm lower, holds through both strikes and backs out."],
  piston:["Ram"," mm","Each strike travels 44 mm. The die holds for 0.4 seconds before easing back to its starting height."],
  hinge:["Handle","°","The handle swings 64°. A damped spring settles the release back at zero."]
};
let verb="piston", stampFrame=0;
function showMechanism(key) {
  verb=key;
  const source=shots.bench.code.split(/\n(?!    )/).filter(line=>line.includes("| "+key+"(")).join("\n");
  const snippet=$("#snippet");
  snippet.textContent=source;
  snippet.innerHTML=snippet.innerHTML.replace(/"[^"]+"|\b(spin|screw|piston|hinge|spring)\b/g,
    s=>s.startsWith('"')?"<span>"+s+"</span>":"<b>"+s+"</b>");
  $("#explain").textContent=descriptions[key][2];
  showValue(stampFrame);
}
function showValue(index) {
  stampFrame=index;
  const [name,unit]=descriptions[verb];
  const value=shots.bench.values[verb][index];
  $("#pressValue").textContent=name+" "+Number(value.toFixed(1))+unit;
}
showMechanism(verb);
buttons("verb",showMechanism);
player("press",(_,t,index)=>showValue(index));

const studies={
  antenna:{
    title:"A sudden stop.<br><em>A slower return.</em>",
    summary:"Rook brakes at 0.82 seconds. The antenna responds to the head’s change in speed, overshoots and settles. The spring is baked into rotation keys.",
    code:"whip | secondary(x, frequency=2.9,\n    damping=.21, gain=1.9)",
    jump:"Jump to braking", alt:"Rook’s antenna sways and comes to rest"
  },
  slope:{
    title:"Four feet.<br><em>One tilted pad.</em>",
    summary:"The pad tilts 13°. Four contact points describe the pod’s boots. Friction slows the slide while the pod spins around the pad normal.",
    code:"pod | ballistic(velocity=(.78,0,.6),\n    floor=.53, normal=(s,0,c), collider=feet,\n    start=.18, spin=172, restitution=.48,\n    friction=.49)",
    jump:"Jump to first contact", alt:"Cargo pod lands on a sloped pad"
  },
  constrained:{
    title:"Follow the guide.<br><em>Respect the stops.</em>",
    summary:"Two hinges turn around the X axis. Each has its own angle limits. A moving guide carries the lamp down the seam while the wrist rotates independently.",
    code:"axes=(x,x), limits=((-110,10),(-15,85)),\ntarget_joint=guide",
    jump:"Jump to the seam", alt:"Rook guides a lamp using two limited hinges"
  },
  sequence:{
    title:"Write one stroke.<br><em>Play it twice.</em>",
    summary:"The die and wheel share one sequence. Changing the cycle length moves both strikes and their event markers. The second strike cues the handle release.",
    code:'use("stroke", at=.4, repeat=2, period=cycle)\nlever | hinge(y, angle=-64,\n    start=event("strike", 2)+.25*cycle,\n    ease=spring())',
    jump:"Jump to the second strike", alt:"Pip repeats a synchronized wheel turn and press stroke"
  }
};
const study=player("study");
function showStudy(key) {
  const spec=studies[key], shot=shots[key];
  study.load(key);
  study.video.setAttribute("aria-label",spec.alt);
  $("#studyKeys").textContent=shot.game.keys+" keys";
  $("#studyTitle").innerHTML=spec.title;
  $("#studySummary").textContent=spec.summary;
  $("#studyCode").textContent=spec.code;
  $("#studySource").href="demos/"+key+".motiva";
  $("#studyAsset").href="demos/"+key+".glb";
  $("#studyEvents").href="demos/"+key+".events.json";
  const time=shot.markers[key==="sequence"?1:0].time;
  $("#studyJump").textContent=spec.jump+" · "+time.toFixed(3)+" s ↗";
  $("#studyJump").onclick=()=>study.seek(time);
}
buttons("study",showStudy);
showStudy("antenna");

const fmt=n=>n.toLocaleString("en-US");
for (const [key,name] of Object.entries(names)) {
  const {dense,game}=shots[key];
  const saved=Math.round(100*(1-game.animation_bytes/dense.animation_bytes));
  const row=$("#assets").insertRow();
  row.innerHTML=`<td><img src="demos/`+key+`.webp" alt="">`+name+`</td>
    <td data-label="Triangles">`+fmt(game.triangles)+`</td>
    <td data-label="Clips">`+game.clips.length+`</td>
    <td data-label="Keys">`+fmt(dense.keys)+" → "+fmt(game.keys)+`</td>
    <td data-label="Data saved"><span><meter min="0" max="100" value="`+saved+`" aria-label="Percent saved"></meter>`+saved+`%</span></td>
    <td><a download href="demos/`+key+`.glb">GLB ↓</a><a download href="demos/`+key+`.motiva">Motion ↓</a></td>`;
  row.querySelector("meter").title=fmt(dense.animation_bytes)+" → "+fmt(game.animation_bytes)+" bytes";
  all("a",row).forEach(a=>a.setAttribute("aria-label",name+" "+a.textContent));
}

function displayStep(i) {
  const {method,hint,args}=shots.workflow[i];
  $("#method").textContent="motiva."+method;
  $("#hint").textContent=hint;
  $("#args").textContent=JSON.stringify(args,null,2).replace(/\[\s+([-\d.,\s]+)\s+\]/g,(_,s)=>"["+s.trim().replace(/\s+/g," ")+"]");
  $("#args").scrollTop=0;
  all(".steps button").forEach((button,j)=>pressed(button,i===j));
}
shots.workflow.forEach(({method},i)=>{
  const button=document.createElement("button");
  button.innerHTML="<span>0"+(i+1)+"</span><b class=prefix>motiva.</b>"+method;
  button.onclick=()=>displayStep(i);
  $(".steps").append(button);
});
displayStep(0);

const stdio='python3 "$PWD/motiva.pyz" mcp --root "$PWD"';
function setClient(client) {
  const prefix={codex:"codex mcp add motiva -- ",claude:"claude mcp add --transport stdio --scope local motiva -- ",stdio:""};
  $("#command").textContent=prefix[client]+stdio;
}
buttons("client",setClient);
setClient("codex");
for (const button of all(".copyButton")) {
  const initial=button.textContent;
  button.onclick=async()=>{
    const target=$("#"+button.dataset.copy);
    try {
      await navigator.clipboard.writeText(target.textContent);
      button.textContent="Copied";
    } catch {
      const range=document.createRange();
      range.selectNodeContents(target);
      getSelection().removeAllRanges();
      getSelection().addRange(range);
      const copied=document.execCommand("copy");
      button.textContent=copied?"Copied":"Selected";
      if (copied) getSelection().removeAllRanges();
    }
    setTimeout(()=>button.textContent=initial,1700);
  };
}
