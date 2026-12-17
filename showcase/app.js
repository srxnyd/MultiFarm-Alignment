'use strict';
const d = window.SHOWCASE;
const $ = id => document.getElementById(id);
const colors = {blue:'#225e9e', pale:'#e9f2fc', ink:'#183653', muted:'#526b85', grid:'#d8e5f1',
  green:'#12745a', red:'#b63d40', grey:'#77889c', purple:'#783caa', teal:'#168086', orange:'#ab6427'};
const presetLabels = {
  fixed:['固定混合引入错误','对比仅名称与固定混合，观察首选和实际输出。'],
  safe:['直接父类保守重排避免错误','在同一类别上切换方法，比较正确候选是否保留。'],
  deep:['祖父类证据触发加分','沿真实祖先路径追踪加分，并核对最终输出。'],
};
const state = {page:'overview', pair:d.presets.fixed[0], source:d.presets.fixed[1], method:0,
  candidate:null, focus:null, local:true, lecture:null, zoom:1, x:0, y:0, offsets:new Map()};
const current = () => d.cases[state.pair];
const source = () => current().categories[state.source];
const ranking = () => source().rankings[state.method];
const format = value => value == null ? '—' : Number(value).toFixed(3);
const signed = value => (value > 0 ? '+' : '') + format(value);
const testSplit = '新方向验证';

function el(tag, content, attrs = {}) {
  const node = document.createElement(tag);
  if (content != null) node.textContent = content;
  Object.entries(attrs).forEach(([k,v]) => node.setAttribute(k,v));
  return node;
}
function svgNode(tag, attrs = {}, content) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  Object.entries(attrs).forEach(([k,v]) => node.setAttribute(k,v));
  if (content != null) node.textContent = content;
  return node;
}
function add(parent, tag, attrs, content) {
  const node = svgNode(tag, attrs, content);
  parent.append(node);
  return node;
}
function type(parent, x, y, content, opts = {}) {
  return add(parent,'text',{x,y,fill:colors.ink,'font-size':23,...opts}, content);
}
function rect(parent,x,y,width,height,fill,attrs={}) {
  return add(parent,'rect',{x,y,width,height,fill,...attrs});
}
function line(parent,x1,y1,x2,y2,stroke=colors.grid,attrs={}) {
  return add(parent,'line',{x1,y1,x2,y2,stroke,...attrs});
}
function tip(node, text) { add(node,'title',{},text); return node; }
function options(select, rows, value) {
  select.replaceChildren(...rows.map(([key,label]) => el('option',label,{value:key})));
  if(value != null) select.value=value;
}
function exportSVG(svg, name) {
  const copy = svg.cloneNode(true);
  copy.setAttribute('width', '1600');
  copy.setAttribute('height', '900');
  copy.setAttribute('preserveAspectRatio','xMidYMid meet');
  const blob = new Blob([new XMLSerializer().serializeToString(copy)],{type:'image/svg+xml;charset=utf-8'});
  const url=URL.createObjectURL(blob), link=el('a',null,{href:url,download:name+'.svg'});
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function figure(container, title, subtitle, className = '') {
  const panel = el('article',null,{class:'figure'});
  const heading = el('div',null,{class:'chart-head'});
  const button = el('button','导出 SVG');
  heading.append(el('h3',title),button);
  const svg = svgNode('svg',{viewBox:'0 0 1600 900',class:className,'aria-label':title,
    'font-family':'Microsoft YaHei, Noto Sans CJK SC, sans-serif',role:'img'});
  rect(svg,0,0,1600,900,'white');
  type(svg,55,70,title,{'font-size':48,'font-weight':700});
  type(svg,57,120,subtitle,{fill:colors.muted,'font-size':25});
  button.onclick = () => exportSVG(svg,title);
  panel.append(heading,svg);
  container.append(panel);
  return svg;
}
function clearOffsets() { state.offsets.clear(); state.zoom=1; state.x=0; state.y=0; }
function page(name) {
  state.page=name;
  for (const id of ['overview','graph','align','analysis']) $(id).hidden=id!==name;
  $('controls').hidden=!['graph','align'].includes(name);
  document.querySelectorAll('[data-page]').forEach(button => {
    if(button.dataset.page===name) button.setAttribute('aria-current','page');
    else button.removeAttribute('aria-current');
  });
  if (name==='graph') renderGraph();
  if (name==='align') renderAlignment();
  if (name==='analysis') renderAnalysis();
}
function updateControls() {
  $('pair').value=state.pair;
  $('method').value=state.method;
  options($('source'),current().categories.map((row,i)=>[i,row.label]),state.source);
  $('lecture').hidden=!state.lecture;
  if(state.lecture) $('lecture-title').textContent=presetLabels[state.lecture][0];
}
function startPreset(key) {
  [state.pair,state.source,state.method,state.candidate]=d.presets[key];
  state.lecture=key; state.focus=null; state.local=true;
  clearOffsets(); updateControls(); page('align');
}
const labelFor = (node, max=28) => node.label.length>max ? node.label.slice(0,max-1)+'…' : node.label;
function classify(origin, row) {
  if(!row.accepted || !origin.gold.length) return colors.grey;
  return row.correct ? colors.green : colors.red;
}
function graphNodes() {
  return current().nodes.map(side => {
    const nodes = new Map(side.map(node=>[node.uri,node]));
    for(const node of side) for (const parent of node.parents) {
      if(!nodes.has(parent)) nodes.set(parent,{uri:parent,label:parent.split(/[#/]/).pop() || parent,parents:[]});
    }
    return nodes;
  });
}
function ancestorDepth(nodes, origin, limit=2) {
  const depths = new Map([[origin,0]]);
  let level=[origin];
  for(let depth=1; depth<=limit; depth++) {
    const next=[];
    for(const id of level) for(const parent of nodes.get(id).parents) {
      if(!depths.has(parent)) { depths.set(parent,depth); next.push(parent); }
    }
    level=next;
  }
  return depths;
}
function renderGraph() {
  $('network').replaceChildren();
  $('scope').textContent=state.local?'查看全图':'查看局部';
  const nodes=graphNodes();
  const focus=state.focus || {side:0,uri:source().uri};
  const keep=nodes.map(()=>new Set());
  const cross=[];
  const focusNodes=ancestorDepth(nodes[focus.side],focus.uri);
  const candidates=state.local ? current().categories.filter(row => focus.side===0
    ? row.uri===source().uri || focusNodes.has(row.uri)
    : row.rankings[state.method].some(candidate=>candidate.target_uri===focus.uri))
    : current().categories;
  function include(side,uri) {
    for(const id of ancestorDepth(nodes[side],uri).keys()) keep[side].add(id);
  }
  include(focus.side,focus.uri);
  include(0,source().uri);
  for(const origin of candidates) {
    include(0,origin.uri);
    for(const row of origin.rankings[state.method]) {
      if(state.local || row.accepted) {
        include(1,row.target_uri);
        if(row.accepted && origin.gold.length) {
          cross.push({from:origin.uri,to:row.target_uri,color:classify(origin,row),row});
        }
      }
    }
  }
  const svg=figure($('network'),'双本体对齐图谱',state.pair+' · '+d.labels[state.method],'graph-svg');
  const legend=[['正确输出',colors.green],['错误输出',colors.red]];
  legend.forEach(([label,color],i)=>{
    line(svg,65+i*325,846,115+i*325,846,color,{'stroke-width':5,'stroke-dasharray':'9 5'});
    type(svg,125+i*325,853,label);
  });
  type(svg,1120,853,'实线箭头指向父类',{fill:colors.muted});
  const clip = add(svg,'clipPath',{id:'network-clip'});
  rect(clip,32,179,1536,633,'white');
  const viewport=add(svg,'g',{'clip-path':'url(#network-clip)'});
  rect(viewport,35,180,1530,630,'#f7faff');
  const group=add(viewport,'g');
  const edgeGroup=add(group,'g'), nodeGroup=add(group,'g');
  const transform=()=>group.setAttribute('transform','translate('+state.x+' '+state.y+') scale('+state.zoom+')');
  transform();
  const points=[new Map(),new Map()];
  const arrow=add(svg,'marker',{id:'parent-arrow',viewBox:'0 0 10 10',refX:9,refY:5,
    markerWidth:6,markerHeight:6,orient:'auto-start-reverse'});
  add(arrow,'path',{d:'M0 0 L10 5 L0 10 Z',fill:'#7189a2'});
  nodes.forEach((map,side)=>{
    const visible=[...map.keys()].filter(uri=>!state.local || keep[side].has(uri));
    const rows=new Map();
    const depth=uri=>ancestorDepth(map,uri,map.size);
    for(const uri of visible) {
      const farthest=Math.max(...depth(uri).values());
      if(!rows.has(farthest)) rows.set(farthest,[]);
      rows.get(farthest).push(uri);
    }
    const maxDepth=Math.max(1,...rows.keys());
    rows.forEach((uris,level)=>{
      const columns=Math.min(4,uris.length), height=570/(maxDepth+1);
      uris.forEach((uri,i)=>{
        const delta=state.offsets.get(side+uri)||[0,0];
        points[side].set(uri,{x:85+side*800+(i%columns+.5)*620/columns+delta[0],
          y:220+height*level+(Math.floor(i/columns)+.5)*height/Math.ceil(uris.length/columns)+delta[1],
          label:map.get(uri).label});
      });
    });
    type(svg,side?1190:410,162,side?'英文会议本体':'中文会议本体',
      {'font-weight':700,'font-size':30,'text-anchor':'middle',fill:side?colors.teal:colors.blue});
  });
  const refresh=[];
  function edge(a,b,stroke,dash,marker,description) {
    const path=add(edgeGroup,'path',{fill:'none',stroke,'stroke-width':dash?3:2,
      ...(dash?{'stroke-dasharray':'9 7',opacity:'.65'}:{}),
      ...(marker?{'marker-end':'url(#parent-arrow)'}:{})});
    tip(path,description);
    function move() {
      const angle=Math.atan2(b.y-a.y,b.x-a.x), dx=14*Math.cos(angle),dy=14*Math.sin(angle);
      path.setAttribute('d','M'+(a.x+dx)+' '+(a.y+dy)+' L'+(b.x-dx)+' '+(b.y-dy));
    }
    refresh.push(move); move();
  }
  for(const crossLink of cross) {
    const {from,to,color,row}=crossLink;
    edge(points[0].get(from),points[1].get(to),color,true,false,row.label+' · '+format(row.confidence));
  }
  points.forEach((sidePoints,side)=>{
    for(const [uri,point] of sidePoints) for(const parent of nodes[side].get(uri).parents) {
      if(sidePoints.has(parent)) edge(point,sidePoints.get(parent),'#7189a2',false,true,'rdfs:subClassOf');
    }
  });
  const highlights = nodes.map((map,side) => {
    if(side===focus.side) return focusNodes;
    const other=focus.side===0 ? (ranking().find(row=>row.target_uri===state.candidate) || ranking()[0]).target_uri : source().uri;
    return ancestorDepth(map,other);
  });
  let drag=null;
  const mouse=event => {
    const point=svg.createSVGPoint(); point.x=event.clientX; point.y=event.clientY;
    return point.matrixTransform(svg.getScreenCTM().inverse());
  };
  function begin(event, point, key, click) {
    if(event.button!==0) return;
    event.stopPropagation();
    const start=mouse(event);
    drag={start,last:start,point,key,click,moved:false};
    svg.setPointerCapture(event.pointerId);
  }
  points.forEach((sidePoints,side)=>{
    for(const [uri,point] of sidePoints) {
      const g=add(nodeGroup,'g',{'data-node':uri,tabindex:0,role:'button','aria-label':point.label});
      const depth=highlights[side].get(uri), ring=[colors.ink,colors.blue,colors.purple][depth];
      if(ring) add(g,'circle',{r:18,fill:'white',stroke:ring,'stroke-width':3});
      add(g,'circle',{r:11,fill:side?colors.teal:colors.blue,stroke:'white','stroke-width':2});
      type(g,0,32,labelFor(point,state.local?34:18),{'font-size':state.local?19:13,'text-anchor':'middle',
        'paint-order':'stroke',stroke:'#f7faff','stroke-width':4});
      tip(g,point.label+'\n'+uri);
      const move=()=>g.setAttribute('transform','translate('+point.x+' '+point.y+')');
      refresh.push(move); move();
      const choose=()=>selectGraphNode(side,uri);
      g.addEventListener('pointerdown',event=>begin(event,point,side+uri,choose));
      g.addEventListener('keydown',event=>{ if(event.key==='Enter'||event.key===' ') {event.preventDefault();choose();} });
    }
  });
  viewport.addEventListener('pointerdown',event=>begin(event));
  svg.addEventListener('pointermove',event=>{
    if(!drag) return;
    const next=mouse(event);
    if(Math.hypot(next.x-drag.start.x,next.y-drag.start.y)>4) drag.moved=true;
    const dx=next.x-drag.last.x,dy=next.y-drag.last.y;
    if(drag.point) {
      drag.point.x+=dx/state.zoom; drag.point.y+=dy/state.zoom;
      const offset=state.offsets.get(drag.key)||[0,0];
      state.offsets.set(drag.key,[offset[0]+dx/state.zoom,offset[1]+dy/state.zoom]);
      refresh.forEach(move=>move());
    } else { state.x+=dx; state.y+=dy; transform(); }
    drag.last=next;
  });
  svg.addEventListener('pointerup',()=>{const action=drag;drag=null;if(action&&!action.moved&&action.click) action.click();});
  svg.addEventListener('pointercancel',()=>{drag=null;});
  function zoom(factor,center={x:800,y:495}) {
    const next=Math.max(.45,Math.min(4,state.zoom*factor));
    state.x=center.x-(center.x-state.x)*next/state.zoom;
    state.y=center.y-(center.y-state.y)*next/state.zoom;
    state.zoom=next;transform();
  }
  svg.addEventListener('wheel',event=>{event.preventDefault();zoom(event.deltaY<0?1.12:1/1.12,mouse(event));},{passive:false});
  $('zoomin').onclick=()=>zoom(1.25);
  $('zoomout').onclick=()=>zoom(.8);
  $('node-info').textContent='当前焦点 · '+nodes[focus.side].get(focus.uri).label+' · '+(state.local?'局部子图':'全图');
  searchNodes();
}
function selectGraphNode(side,uri) {
  state.focus={side,uri};
  if(side===0){
    const index=current().categories.findIndex(row=>row.uri===uri);
    if(index>=0) {state.source=index;state.candidate=null;}
  } else state.candidate=uri;
  updateControls();renderGraph();
}
function searchNodes() {
  const query=$('query').value.trim().toLocaleLowerCase(), hits=[];
  if(query) graphNodes().forEach((side,index)=>{
    for(const node of side.values()) if((node.label+' '+node.uri).toLocaleLowerCase().includes(query))
      hits.push([JSON.stringify([index,node.uri]),(index?'EN · ':'中文 · ')+node.label]);
  });
  options($('hits'),hits.length?hits:[['',query?'无匹配节点':'输入名称以搜索']]);
}

function renderAlignment() {
  const rows=ranking();
  const chosen=rows.find(row=>row.target_uri===state.candidate)||rows[0];
  state.candidate=chosen.target_uri;
  $('ranks').replaceChildren(); $('trace').replaceChildren();
  const first=rows[0], result=first.accepted?(source().gold.length?(first.correct?'正确输出':'错误输出'):'已输出 · 来源类别无参考'):'未通过输出阈值';
  const svg=figure($('ranks'),'候选类别动态重排',source().label+' · '+d.labels[state.method]+' · '+result+' · 阈值 '+format(current().metrics[state.method].threshold));
  rows.forEach((row,i)=>{
    const y=200+i*155, color=classify(source(),row);
    const group=add(svg,'g',{tabindex:0,role:'button','aria-label':'查看 '+row.label,style:'cursor:pointer'});
    rect(group,54,y-47,1492,137,row===chosen?'#e9f2fc':'#f5f8fc',{rx:10});
    type(group,80,y,'#'+row.rank+'  '+row.label,{'font-size':32,'font-weight':700});
    rect(group,80,y+16,950,19,'#dae6f2',{rx:7});
    rect(group,80,y+16,950*Math.max(0,Math.min(1,row.score)),19,color,{rx:7});
    type(group,83,y+70,
      '名称分 '+format(row.name_score)+'    结构分 '+format(state.method===0?null:(state.method>2?row.ancestor_score:row.parent_score))+
      '    调整 '+signed(row.adjustment)+'    排序分 '+format(row.score)+'    输出置信分 '+format(row.confidence));
    type(group,1515,y,row.correct?'参考答案':row.accepted?'已输出':'候选',
      {'text-anchor':'end',fill:row.correct?colors.green:color});
    const pick=()=>{state.candidate=row.target_uri;renderAlignment();};
    group.addEventListener('click',pick);
    group.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();pick();}});
  });
  line(svg,65,710,1535,710);
  type(svg,70,755,'所选候选在五种方法中的排名与排序分',{'font-weight':700,'font-size':28});
  d.labels.forEach((label,i)=>{
    const row=source().rankings[i].find(candidate=>candidate.target_uri===chosen.target_uri);
    type(svg,74+i*304,804,label,{fill:i===state.method?colors.blue:colors.muted,'font-size':24});
    type(svg,74+i*304,846,row?'第 '+row.rank+' 名 · '+format(row.score):'未进前三',{'font-size':28,'font-weight':700});
  });
  $('candidate').replaceChildren(...rows.map(row=>{
    const button=el('button','查看证据 · '+row.label,{'aria-pressed':row===chosen});
    button.onclick=()=>{state.candidate=row.target_uri;renderAlignment();};
    return button;
  }));
  renderTrace(chosen);
}
function renderTrace(row) {
  const hasAncestor=row.ancestor_score!=null;
  const hasParent=state.method!==0 && row.source_parent && row.target_parent;
  const svg=figure($('trace'),'两层祖先证据追踪',source().label+' ↔ '+row.label+' · '+d.labels[state.method]);
  const paths=hasAncestor?[row.source_path.split(' → '),row.target_path.split(' → ')]:
    hasParent?[[source().label,row.source_parent],[row.label,row.target_parent]]:[[source().label],[row.label]];
  paths.forEach((nodes,side)=>{
    const start=side?1010:95, midpoint=start+245;
    type(svg,midpoint,192,side?'英文候选':'中文类别',{'text-anchor':'middle','font-weight':700,'font-size':31});
    nodes.forEach((label,depth)=>{
      const y=542-depth*141, selected=depth===nodes.length-1&&(hasAncestor||hasParent);
      if(depth){
        line(svg,midpoint,y+83,midpoint,y+140,colors.grey,{'stroke-width':4});
        add(svg,'path',{d:'M'+(midpoint-11)+' '+(y+97)+' L'+midpoint+' '+(y+81)+' L'+(midpoint+11)+' '+(y+97),fill:'none',stroke:colors.grey,'stroke-width':3});
        type(svg,midpoint+20,y+114,'subClassOf',{fill:colors.muted,'font-size':19});
      }
      rect(svg,start,y,490,81,selected?'#e7f4ed':colors.pale,{rx:10,stroke:selected?colors.green:colors.grid,'stroke-width':2});
      type(svg,midpoint,y+49,label,{'text-anchor':'middle','font-size':label.length>30?24:30});
    });
  });
  if(hasAncestor||hasParent){
    const y1=582-(paths[0].length-1)*141, y2=582-(paths[1].length-1)*141;
    line(svg,585,y1,1010,y2,colors.green,{'stroke-dasharray':'10 7','stroke-width':4});
    type(svg,797,(y1+y2)/2-23,'实际采用的祖先节点',{'text-anchor':'middle',fill:colors.green});
  }
  const decay=hasAncestor?d.decay**(row.source_depth+row.target_depth-2):null;
  const raw=hasAncestor?row.ancestor_similarity:(hasParent?row.parent_score:null);
  const facts=[['原始相似度',format(raw)],['中文 / 英文深度',hasAncestor?row.source_depth+' / '+row.target_depth:hasParent?'1 / 1':'—'],
    ['距离衰减系数',format(hasParent&&!hasAncestor?1:decay)],['有效结构分',format(hasAncestor?row.ancestor_score:raw)],['实际调整',signed(row.adjustment)]];
  facts.forEach(([label,value],i)=>{
    const x=62+i*300;
    rect(svg,x,688,278,112,'#eef4fb',{rx:9});
    type(svg,x+16,729,label,{fill:colors.muted});
    type(svg,x+16,778,value,{'font-size':33,'font-weight':700});
  });
  const baseline=source().rankings[0][0], first=ranking()[0];
  const changed=baseline.accepted!==first.accepted || (first.accepted && first.target_uri!==baseline.target_uri);
  const message=state.method===0?'名称基线仅使用名称分。':!hasAncestor&&!hasParent?'存档中没有可追溯的祖先路径。':
    (changed?'相对仅名称，实际输出发生变化。':'相对仅名称，实际输出相同。');
  type(svg,62,857,message,{fill:colors.muted});
}
const methodColors=[colors.blue,colors.orange,colors.teal,colors.purple,'#44778e'];
function grid(svg,max,{x=120,y=190,w=1370,h=540,places=2}={}) {
  for(let step=0;step<=5;step++){
    const yy=y+h-h*step/5;
    line(svg,x,yy,x+w,yy);
    type(svg,x-15,yy+8,(max*step/5).toFixed(places),{'text-anchor':'end','font-size':23,fill:colors.muted});
  }
}
function labels(svg,labels,namesColors,x=125,y=845,spacing=278) {
  labels.forEach((label,i)=>{
    rect(svg,x+i*spacing,y-19,20,20,namesColors[i],{rx:3});
    type(svg,x+i*spacing+31,y,label,{'font-size':25});
  });
}
function renderAnalysis() {
  const target=$('charts');target.replaceChildren();
  const split=$('split').value, mode=$('mode').value, comparison=Number($('comparison').value);
  const {count,methods}=d.analysis[split];
  const subtitle=split+' · '+count+' 个方向';
  $('analysis-note').textContent=split===testSplit?'六个验证方向涉及已有本体组合，宏平均对各方向等权。':'本页统计仅包含所选分组。';
  let svg=figure(target,'Precision、Recall 与 F1',subtitle+' · 方向宏平均');
  grid(svg,1);
  ['precision','recall','f1'].forEach((key,i)=>{
    const start=172+i*454;
    methods.forEach((row,j)=>{
      const h=row[key]*540, x=start+j*72;
      tip(rect(svg,x,730-h,56,h,methodColors[j],{rx:4}),d.labels[j]+' · '+format(row[key]));
      type(svg,x+28,716-h,format(row[key]),{'text-anchor':'middle','font-size':19});
    });
    type(svg,start+174,776,['Precision','Recall','F1'][i],{'text-anchor':'middle','font-weight':700,'font-size':29});
  });
  labels(svg,d.labels,methodColors,90,852,280);

  svg=figure(target,'TP、FP 与 FN',subtitle+' · 按匹配对汇总');
  const outcomes=['tp','fp','fn'], outcomeColors=[colors.green,colors.red,colors.grey];
  const max=Math.max(5,Math.ceil(Math.max(...methods.map(row=>row.tp+row.fp+row.fn))/10)*10);
  grid(svg,max,{places:0});
  methods.forEach((row,i)=>{
    const x=178+i*275;
    let y=730;
    outcomes.forEach((k,j)=>{
      const height=540*row[k]/max; y-=height;
      tip(rect(svg,x,y,157,height,outcomeColors[j]),k.toUpperCase()+' '+row[k]);
      if(height>22) type(svg,x+78,y+height/2+8,row[k],{'text-anchor':'middle',fill:'white','font-weight':700});
    });
    type(svg,x+78,775,d.labels[i],{'text-anchor':'middle'});
  });
  labels(svg,['TP 命中','FP 误匹配','FN 漏匹配'],outcomeColors,410,852,275);

  svg=figure(target,'匹配正确性变化',subtitle+' · 仅名称 → '+d.labels[comparison]+' · '+mode+' · 仅含有参考的源类别');
  const moves=methods[comparison].modes[mode];
  const flow=[['still_correct','仍正确',0,0,colors.green],['introduced_error','引入错误',0,1,colors.red],
    ['corrected_error','纠正错误',1,0,colors.teal],['still_wrong','仍未命中',1,1,colors.grey]];
  const total=flow.reduce((sum,[key])=>sum+moves[key],0), scale=480/Math.max(total,1);
  const left=[230,280+scale*(moves.still_correct+moves.introduced_error)];
  const right=[230,280+scale*(moves.still_correct+moves.corrected_error)];
  const l=left.slice(),r=right.slice();
  type(svg,315,185,'仅名称',{'text-anchor':'middle','font-weight':700});
  type(svg,1285,185,d.labels[comparison],{'text-anchor':'middle','font-weight':700});
  for(const [key,label,a,b,color] of flow) {
    const height=moves[key]*scale;
    if(height) {
      const y1=l[a],y2=r[b], x1=340,x2=1260;
      const path='M'+x1+' '+y1+' C650 '+y1+' 950 '+y2+' '+x2+' '+y2+
        ' L'+x2+' '+(y2+height)+' C950 '+(y2+height)+' 650 '+(y1+height)+' '+x1+' '+(y1+height)+' Z';
      tip(add(svg,'path',{d:path,fill:color,opacity:.54}),label+' '+moves[key]);
    }
    l[a]+=height;r[b]+=height;
  }
  for(let i=0;i<2;i++){
    const label=i?'未命中':'正确', color=i?colors.grey:colors.green;
    rect(svg,310,left[i],30,l[i]-left[i],color);
    rect(svg,1260,right[i],30,r[i]-right[i],color);
    type(svg,292,left[i]+26,label+' '+Math.round((l[i]-left[i])/scale),{'text-anchor':'end'});
    type(svg,1308,right[i]+26,label+' '+Math.round((r[i]-right[i])/scale));
  }
  labels(svg,flow.map(([key,label])=>label+' '+moves[key]),flow.map(item=>item[4]),300,846,300);

  const scatter=[];
  Object.values(d.cases).filter(item=>item.split===split).forEach(item=>{
    for(const origin of item.categories) for(const row of origin.rankings[3]) {
      if(row.ancestor_score!=null && origin.gold.length) scatter.push({origin,row,pair:item.name});
    }
  });
  svg=figure(target,'名称相似度与层级相似度',subtitle+' · 两层祖先保守方法前三候选 · 有参考且有结构分 · '+scatter.length+' 点');
  const plot={x:165,y:192,w:1260,h:526};
  grid(svg,1,plot);
  for(let i=0;i<=5;i++){
    const x=plot.x+plot.w*i/5;
    line(svg,x,plot.y,x,plot.y+plot.h);
    type(svg,x,755,(i/5).toFixed(1),{'text-anchor':'middle'});
  }
  for(const {origin,row,pair} of scatter){
    const cx=plot.x+plot.w*row.name_score,cy=plot.y+plot.h*(1-row.ancestor_score);
    tip(add(svg,'circle',{cx,cy,r:6.5,fill:row.correct?colors.green:colors.red,opacity:.55}),
      pair+' · '+origin.label+' ↔ '+row.label+' · '+format(row.name_score)+' / '+format(row.ancestor_score));
  }
  type(svg,800,802,'名称相似度',{'text-anchor':'middle','font-weight':700});
  type(svg,53,470,'层级相似度',{transform:'rotate(-90 53 470)','text-anchor':'middle','font-weight':700});
  labels(svg,['参考正确','参考不匹配'],[colors.green,colors.red],565,852,265);

  svg=figure(target,'结构加分与输出变化',subtitle+' · 源类别 × 方向 · 以仅名称为基线');
  const counts=methods.slice(2).map(row=>row.modes['实际输出']);
  const keys=['bonus_sources','two_level_bonus_sources','changed_all_sources'];
  const tColors=[colors.blue,colors.teal,colors.orange];
  const top=Math.max(5,Math.ceil(Math.max(...counts.map(row=>row.bonus_sources))/10)*10);
  grid(svg,top,{places:0});
  counts.forEach((row,i)=>{
    const x=220+i*448;
    keys.forEach((key,j)=>{
      const value=row[key], height=value/top*540;
      rect(svg,x+j*100,730-height,79,height,tColors[j],{rx:4});
      type(svg,x+39+j*100,716-height,value,{'text-anchor':'middle','font-weight':700,'font-size':26});
    });
    type(svg,x+140,778,d.labels[i+2],{'text-anchor':'middle'});
  });
  labels(svg,['触发加分','其中使用祖父类','实际输出变化'],tColors,325,850,350);
}

Object.entries(presetLabels).forEach(([key,[title,description]])=>{
  const button=el('button',title,{class:'case'});
  button.append(el('small',description));
  button.onclick=()=>startPreset(key);$('cases').append(button);
});
const test=d.analysis[testSplit];
for(const [title,value] of [
  ['可切换方法',d.labels.length],['验证方向',test.count],
  ['两层祖先触发加分',test.methods[3].modes['实际输出'].bonus_sources],
  ['两层祖先宏平均 F1',format(test.methods[3].f1)],
]){
  const item=el('div',title);
  item.append(el('strong',value));$('summary').append(item);
}
document.querySelectorAll('[data-page]').forEach(button=>{button.onclick=()=>page(button.dataset.page);});
options($('pair'),Object.entries(d.cases).map(([name,entry])=>[name,name+' · '+entry.split]));
options($('method'),d.labels.map((label,i)=>[i,label]));
options($('split'),Object.keys(d.analysis).map(key=>[key,key]),testSplit);
options($('comparison'),d.labels.slice(1).map((label,i)=>[i+1,label]),1);
$('pair').onchange=()=>{state.pair=$('pair').value;state.source=0;state.lecture=null;state.focus=null;
  state.candidate=null;clearOffsets();updateControls();page(state.page);};
$('source').onchange=()=>{state.source=Number($('source').value);state.focus=null;state.candidate=null;
  clearOffsets();page(state.page);};
$('method').onchange=()=>{state.method=Number($('method').value);page(state.page);};
$('query').oninput=searchNodes;
$('locate').onclick=()=>{if(!$('hits').value)return;clearOffsets();selectGraphNode(...JSON.parse($('hits').value));};
$('query').onkeydown=event=>{if(event.key==='Enter')$('locate').click();};
$('scope').onclick=()=>{state.local=!state.local;clearOffsets();renderGraph();};
$('reset').onclick=()=>{clearOffsets();renderGraph();};
for(const id of ['split','mode','comparison']) $(id).onchange=renderAnalysis;
$('next').onclick=()=>{
  const keys=Object.keys(presetLabels);
  startPreset(keys[(keys.indexOf(state.lecture)+1)%keys.length]);
};
$('full').onclick=async()=>{
  const root=document.documentElement;
  if(root.classList.contains('lecture-view')) {
    root.classList.remove('lecture-view');
    $('full').textContent='课堂全屏';
    return;
  }
  try {
    if(document.fullscreenElement) await document.exitFullscreen();
    else await root.requestFullscreen();
  } catch {
    root.classList.add('lecture-view');
    $('full').textContent='退出课堂视图';
    $('full').title='按 F11 可隐藏浏览器工具栏';
  }
};
document.addEventListener('fullscreenchange',()=>{
  $('full').textContent=document.fullscreenElement?'退出全屏':'课堂全屏';
});
updateControls();
page('overview');
