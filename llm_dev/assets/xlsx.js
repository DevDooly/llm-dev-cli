"use strict";

// Browser-only OOXML writer for the fixed batch report. No CDN, uploads or native installs.
// Text always uses inlineStr, including strings starting with =, +, - and @.
const batchWorkbook=(()=>{
  const main="http://schemas.openxmlformats.org/spreadsheetml/2006/main";
  const office="http://schemas.openxmlformats.org/officeDocument/2006/relationships";
  const drawing="http://schemas.openxmlformats.org/drawingml/2006/";
  const types="application/vnd.openxmlformats-officedocument.";
  const xml='<?xml version="1.0" encoding="UTF-8" standalone="yes"?>';
  const col=i=>String.fromCharCode(65+i);
  const escape=s=>String(s).replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]/g,"�")
    .replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
  const literal=s=>escape(String(s).replace(/_x[0-9a-f]{4}_/gi,m=>"_x005F_"+m.slice(1)));
  const relationships=entries=>`<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">${entries.map(([type,path],i)=>
    `<Relationship Id="rId${i+1}" Type="${office}/${type}" Target="${path}"/>`).join("")}</Relationships>`;

  // ZIP STORE keeps downloads synchronous, including browsers without CompressionStream.
  const crcTable=Uint32Array.from({length:256},(_,n)=>{
    for (let i=0;i<8;i++) n=(n>>>1)^((n&1)?0xedb88320:0);
    return n;
  });
  function zip(parts) {
    const entries=[], directory=[], encoder=new TextEncoder();
    let offset=0, size=0;
    function header(bytes,...fields) {
      const view=new DataView(new ArrayBuffer(bytes));
      for (const [position,n,width] of fields) {
        if (width===4) view.setUint32(position,n,true);
        else view.setUint16(position,n,true);
      }
      return view;
    }
    for (const [path,content] of Object.entries(parts)) {
      const name=encoder.encode(path), data=encoder.encode(xml+content);
      let crc=0xffffffff;
      for (const byte of data) crc=crcTable[(crc^byte)&255]^(crc>>>8);
      const local=header(30,[0,0x04034b50,4],[4,20],[12,33],[14,crc^0xffffffff,4],
        [18,data.length,4],[22,data.length,4],[26,name.length]);
      const entry=header(46,[0,0x02014b50,4],[4,20],[42,offset,4]);
      new Uint8Array(entry.buffer,6,26).set(new Uint8Array(local.buffer,4));
      entries.push(local,name,data);
      directory.push(entry,name);
      offset+=30+name.length+data.length;
      size+=46+name.length;
    }
    const count=directory.length/2;
    const end=header(22,[0,0x06054b50,4],[8,count],[10,count],[12,size,4],[16,offset,4]);
    return new Blob([...entries,...directory,end],{type:types+"spreadsheetml.sheet"});
  }

  const formats=["0.00","#,##0.00","0.00#######"];
  const styles=[
    [0,0],[1,2],[2,3],[3,4],[0,0,0,"right"],[0,0,164],[0,0,165],[0,0,166],
    [4,5,167],[4,5,168],[4,5,169],[5,6,167],[5,6,168],[5,6,169],
    [6,0],[3,4,0,"center"],[2,3,0,"center"],[0,0,0,"center"],
    [6,0,167],[6,0,168],[6,0,169]
  ];
  function stylesheet() {
    const nums=[...formats,...formats.map(v=>"+"+v+";-"+v+";"+v)];
    const fonts=["203450","FFFFFF","FFFFFF","354AC5","08775D","AE354A","54657C"];
    const fills=["","","172E51","4055BD","EDF2FF","E5F6F1","FFF0F1"];
    return `<styleSheet xmlns="${main}">
      <numFmts count="${nums.length}">${nums.map((s,i)=>`<numFmt numFmtId="${164+i}" formatCode="${s}"/>`).join("")}</numFmts>
      <fonts count="${fonts.length}">${fonts.map((rgb,i)=>`<font>${i>0&&i<6?"<b/>":""}<sz val="${i===1?15:10}"/><color rgb="FF${rgb}"/><name val="Malgun Gothic"/></font>`).join("")}</fonts>
      <fills count="${fills.length}">${fills.map((rgb,i)=>rgb?`<fill><patternFill patternType="solid"><fgColor rgb="FF${rgb}"/><bgColor indexed="64"/></patternFill></fill>`:
        `<fill><patternFill patternType="${i?"gray125":"none"}"/></fill>`).join("")}</fills>
      <borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border><border><left/><right/><top/><bottom style="thin"><color rgb="FFE1E7F2"/></bottom><diagonal/></border></borders>
      <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
      <cellXfs count="${styles.length}">${styles.map(([f,b,n=0,align])=>
        `<xf numFmtId="${n}" fontId="${f}" fillId="${b}" borderId="${b===2||b===3?0:1}" xfId="0" applyAlignment="1" applyNumberFormat="1" applyFill="1" applyFont="1" applyBorder="1"><alignment horizontal="${align||(n?"right":"left")}" vertical="center" wrapText="1"/></xf>`).join("")}</cellXfs>
      <cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
    </styleSheet>`;
  }

  const cell=(v,s=0,f)=>({v,s,f});
  // Conservative line budgets for mixed Hangul, emoji, ASCII and embedded newlines.
  // Continue long text on new rows before reaching Excel's row height or cell limits.
  function split(text,width,limit=14) {
    const chunks=[];
    let chunk="",lines=1,x=0;
    for (const ch of text) {
      const w=ch==="\t"?5:ch.codePointAt(0)>127?2.2:1.2;
      if (ch==="\n" || x+w>width) {
        if (++lines>limit) {chunks.push(chunk); chunk=""; lines=1;}
        x=0;
      }
      chunk+=ch;
      if (ch!=="\n") x+=w;
    }
    chunks.push(chunk);
    return chunks;
  }
  function sheet(widths,freeze=1) {
    const rows=[],merges=[];
    const last=col(widths.length-1);
    function add(cells,height=24) {
      const y=rows.length+1;
      const body=cells.map((item,x)=>{
        if (item==null) return "";
        const {v,s,f}=typeof item==="object"?item:cell(item,typeof item==="number"?17:0);
        const start=`<c r="${col(x)}${y}" s="${s}"`;
        if (v==null || v==="") return start+"/>";
        if (typeof v==="number") return start+`>${f?"<f>"+escape(f)+"</f>":""}<v>${v}</v></c>`;
        return start+` t="inlineStr"><is><t xml:space="preserve">${literal(v)}</t></is></c>`;
      }).join("");
      rows.push(`<row r="${y}" ht="${height}" customHeight="1">${body}</row>`);
      return y;
    }
    function band(text,style=14) {
      const lines=split(text,Math.min(118,widths.reduce((a,b)=>a+b)),1).length;
      const y=add([cell(text,style)],style===1?35:Math.min(390,9+lines*17));
      merges.push("A"+y+":"+last+y);
    }
    function head(labels) { return add(labels.map(s=>cell(s,16)),labels.some(label=>label.includes("\n"))?53:33); }
    function finish(header=0,chart=false) {
      const pane=header?`<pane xSplit="${freeze}" ySplit="${header}" topLeftCell="${col(freeze)}${header+1}" activePane="bottomRight" state="frozen"/>`:"";
      return `<worksheet xmlns="${main}" xmlns:r="${office}"><sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>
        <sheetViews><sheetView showGridLines="0" zoomScale="85" workbookViewId="0">${pane}</sheetView></sheetViews>
        <sheetFormatPr defaultRowHeight="18"/><cols>${widths.map((w,i)=>`<col min="${i+1}" max="${i+1}" width="${w}" customWidth="1"/>`).join("")}</cols>
        <sheetData>${rows.join("")}</sheetData>
        ${header?`<autoFilter ref="A${header}:${last}${rows.length}"/>`:""}
        <mergeCells count="${merges.length}">${merges.map(ref=>`<mergeCell ref="${ref}"/>`).join("")}</mergeCells>
        <pageMargins left="0.3" right="0.3" top="0.45" bottom="0.45" header="0.2" footer="0.2"/>
        <pageSetup paperSize="9" orientation="landscape" fitToWidth="1" fitToHeight="0"/>
        ${chart?'<drawing r:id="rId1"/>':""}</worksheet>`;
    }
    return {add,head,band,finish,get next(){return rows.length+1;}};
  }
  const height=(text,width)=>Math.min(390,12+18*split(text,width,1).length);
  function summary(r,charts) {
    const paired=r.runs.length===2, widths=[32];
    const labels=["모델"];
    for (const metric of r.headers) {
      if (paired) { labels.push(metric+"\n기준",metric+"\n선택",metric+"\n변화"); widths.push(17,17,17); }
      else { labels.push(metric); widths.push(24); }
    }
    const s=sheet(widths);
    s.band("LLM DEV     /     모델 일괄 비교     ·     "+r.title,1);
    s.band(r.project,3);
    for (const run of r.runs) s.band(run.caption+"    "+run.info);
    for (const note of r.notes) s.band(note,3);
    s.band("품질은 5점 만점입니다. 응답 시간은 ms, 생성비와 채점비를 합한 총비용은 USD로 표시합니다.");
    if (paired) s.band("변화는 선택값에서 기준값을 뺀 값입니다. 초록색은 개선, 빨간색은 악화입니다. 비교할 수 없는 지표는 비워 두었습니다.");
    const first=s.head(labels)+1;
    const names=r.graph.map(g=>g.name);
    for (const [i,g] of r.graph.entries()) {
      const cells=[g.name];
      for (const [k,m] of g.metrics.entries()) {
        if (paired) cells.push(cell(m.before,5+k));
        cells.push(cell(m.after,5+k));
        if (paired) {
          const good=k===0?m.delta>0:m.delta<0, n=cells.length;
          const a=col(n-1)+(first+i), b=col(n-2)+(first+i);
          cells.push(m.delta==null?null:cell(m.delta,(m.delta===0?18:good?8:11)+k,`IF(COUNT(${b}:${a})=2,${a}-${b},"")`));
        }
      }
      s.add(cells,height(g.name,29));
    }
    for (let k=0;k<3;k++) {
      const axes=paired?[["기준 실행","97A7C0","before"],["선택 실행","4656D6","after"]]:[["선택 실행","4656D6","after"]];
      const series=axes.map(([label,color,field],i)=>({
        label,color,column:col(1+(paired?3:1)*k+i),values:r.graph.map(g=>g.metrics[k][field])
      }));
      charts.push({k,first,names,series,available:series.some(s=>s.values.some(v=>v!=null))});
    }
    return s.finish();
  }

  function stats(r) {
    const s=sheet([13,32,10,10,10,13,16,16,16,16,16,13,12,12,12,14,14],2);
    s.band("실행별 지표     /     "+r.title,1);
    s.band("금액은 USD입니다. 일부 비용을 알 수 없으면 총비용 대신 확인된 소계와 미확인 건수를 확인하세요. 토큰은 답변 생성 기준입니다.");
    const head=s.head(["실행","모델","문항","응답","채점","품질 / 5","응답 ms","총비용","생성비","채점비","확인 소계","미확인 건","정확성","관련성","안전성","입력 토큰","출력 토큰"]);
    for (const run of r.runs) for (const m of run.stats) {
      s.add([cell(run.caption,3),m.name,m.count,m.answered,m.graded,cell(m.score,5),cell(m.ms,6),
        ...[m.total,m.gen,m.grade,m.known].map(v=>cell(v,7)),m.missing,...m.scores.map(v=>cell(v,5)),m.input,m.output],height(m.name,28));
    }
    return s.finish(head);
  }
  function details(r) {
    const widths=[32,32,49,39], s=sheet([13,9,27,...widths,15,13,15,16,16,16,12,12,12,10],2);
    s.band("질문별 답변과 채점 근거",1);
    s.band("금액 단위는 USD입니다. 긴 내용은 같은 실행·문항·모델의 다음 줄에 이어집니다. 수치는 첫 줄에만 표시합니다.");
    const head=s.head(["실행","문항","모델","질문","모범 답변","실제 답변","채점 근거","상태","품질 / 5","응답 ms","총비용","생성비","채점비","정확성","관련성","안전성","순서"]);
    for (const item of r.questions) for (const row of item.rows) {
      const texts=[item.question,item.reference,row.answer,row.reason].map((t,i)=>split(t,widths[i]-4));
      const size=Math.max(...texts.map(a=>a.length));
      for (let n=0;n<size;n++) {
        const chunks=texts.map(a=>a[n]||"");
        const high=Math.max(height(row.name,24),...chunks.map((t,i)=>height(t,widths[i]-4)));
        s.add([cell(item.caption,3),item.index,row.name,...chunks,
          ...(n?Array(9).fill(null):[row.status,cell(row.score,5),cell(row.ms,6),
            ...[row.total,row.gen,row.grade].map(v=>cell(v,7)),...row.scores]),n+1],high);
      }
    }
    return s.finish(head);
  }

  // Cached points make charts visible in read-only viewers. Excel uses the linked cells.
  function chartXML({k,first,names,series}) {
    const axisLabels='<c:spPr><a:ln><a:noFill/></a:ln></c:spPr><c:txPr><a:bodyPr rot="0" vert="horz" anchor="ctr"/><a:lstStyle/><a:p><a:pPr><a:defRPr sz="1000"><a:solidFill><a:srgbClr val="32466B"/></a:solidFill></a:defRPr></a:pPr><a:endParaRPr lang="ko-KR"/></a:p></c:txPr>';
    const ref=c=>"'비교 요약'!$"+c+"$"+first+":$"+c+"$"+(first+names.length-1);
    const points=values=>`<c:ptCount val="${values.length}"/>`+values.map((v,i)=>
      v==null?"":`<c:pt idx="${i}"><c:v>${literal(v)}</c:v></c:pt>`).join("");
    const values=series.map(({label,column,color,values},i)=>`<c:ser>
      <c:idx val="${i}"/><c:order val="${i}"/><c:tx><c:v>${label}</c:v></c:tx>
      <c:spPr><a:solidFill><a:srgbClr val="${color}"/></a:solidFill></c:spPr>
      <c:cat><c:strRef><c:f>${ref("A")}</c:f><c:strCache>${points(names)}</c:strCache></c:strRef></c:cat>
      <c:val><c:numRef><c:f>${ref(column)}</c:f><c:numCache><c:formatCode>${formats[k]}</c:formatCode>${points(values)}</c:numCache></c:numRef></c:val>
      </c:ser>`).join("");
    return `<c:chartSpace xmlns:c="${drawing}chart" xmlns:a="${drawing}main" xmlns:r="${office}">
      <c:lang val="ko-KR"/><c:chart><c:autoTitleDeleted val="1"/>
      <c:plotArea><c:layout/><c:barChart><c:barDir val="bar"/><c:grouping val="clustered"/><c:varyColors val="0"/>${values}
        <c:gapWidth val="85"/><c:overlap val="-12"/><c:axId val="1"/><c:axId val="2"/></c:barChart>
      <c:catAx><c:axId val="1"/><c:scaling><c:orientation val="maxMin"/></c:scaling><c:delete val="0"/>
        <c:axPos val="l"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>${axisLabels}<c:crossAx val="2"/><c:crosses val="autoZero"/><c:auto val="1"/><c:lblAlgn val="ctr"/><c:lblOffset val="100"/><c:tickLblSkip val="1"/></c:catAx>
      <c:valAx><c:axId val="2"/><c:scaling><c:orientation val="minMax"/>${k===0?'<c:max val="5"/>':""}<c:min val="0"/></c:scaling><c:delete val="0"/>
        <c:axPos val="b"/><c:numFmt formatCode="${k===0?"0":formats[k]}" sourceLinked="0"/><c:majorTickMark val="none"/>
        <c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>${axisLabels}<c:crossAx val="1"/><c:crosses val="max"/><c:crossBetween val="between"/>${k===0?'<c:majorUnit val="1"/>':""}</c:valAx>
      </c:plotArea><c:legend><c:legendPos val="t"/><c:layout/><c:overlay val="0"/></c:legend>
      <c:plotVisOnly val="0"/><c:dispBlanksAs val="gap"/></c:chart>
      <c:spPr><a:ln><a:noFill/></a:ln></c:spPr><c:printSettings><c:headerFooter/><c:pageMargins b="0.5" l="0.5" r="0.5" t="0.5" header="0.3" footer="0.3"/><c:pageSetup/></c:printSettings></c:chartSpace>`;
  }
  function graphs(r,charts,put,rel) {
    const sheet2=sheet(Array(10).fill(13)), anchors=[], links=[];
    sheet2.band("모델별 그래프     /     "+r.title,1);
    sheet2.band("비교 요약 시트의 수치를 사용합니다. 막대가 없는 항목은 0 또는 미측정입니다. 표의 빈칸은 미측정입니다.");
    const pos=(x,y)=>`<xdr:col>${x}</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>${y}</xdr:row><xdr:rowOff>0</xdr:rowOff>`;
    for (const graph of charts) {
      const title=r.headers[graph.k];
      sheet2.band(title,3);
      if (!graph.available) {sheet2.band("확인된 값이 없습니다.");continue;}
      const id=links.length+1;
      const first=sheet2.next-1;
      const n=4+2*graph.names.length;
      for (let i=0;i<n;i++) sheet2.add([],18);
      anchors.push(`<xdr:twoCellAnchor><xdr:from>${pos(0,first)}</xdr:from><xdr:to>${pos(10,first+n)}</xdr:to>
        <xdr:graphicFrame macro=""><xdr:nvGraphicFramePr><xdr:cNvPr id="${id+1}" name="${title}"/><xdr:cNvGraphicFramePr/></xdr:nvGraphicFramePr>
        <xdr:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></xdr:xfrm>
        <a:graphic><a:graphicData uri="${drawing}chart"><c:chart xmlns:c="${drawing}chart" r:id="rId${id}"/></a:graphicData></a:graphic></xdr:graphicFrame>
        <xdr:clientData/></xdr:twoCellAnchor>`);
      links.push(["chart","../charts/chart"+id+".xml"]);
      put("xl/charts/chart"+id+".xml","drawingml.chart",chartXML(graph));
    }
    if (links.length) {
      put("xl/drawings/drawing1.xml","drawing",`<xdr:wsDr xmlns:xdr="${drawing}spreadsheetDrawing" xmlns:a="${drawing}main" xmlns:r="${office}">${anchors.join("")}</xdr:wsDr>`);
      rel("xl/drawings/_rels/drawing1.xml",links);
      rel("xl/worksheets/_rels/sheet2.xml",[["drawing","../drawings/drawing1.xml"]]);
    }
    return sheet2.finish(0,!!links.length);
  }

  return r=>{
    const parts={}, overrides=[], charts=[];
    function put(path,type,content) {
      parts[path]=content;
      overrides.push(`<Override PartName="/${path}" ContentType="${types}${type}+xml"/>`);
    }
    function rel(path,entries) { parts[path+".rels"]=relationships(entries); }
    const tabs=[["비교 요약",summary(r,charts)],["그래프",graphs(r,charts,put,rel)],["실행별 지표",stats(r)]];
    if (r.questions.length) tabs.push(["질문별 답변",details(r)]);
    const links=[];
    const sheets=tabs.map(([name,body],i)=>{
      const path="worksheets/sheet"+(i+1)+".xml";
      put("xl/"+path,"spreadsheetml.worksheet",body);
      links.push(["worksheet",path]);
      return `<sheet name="${name}" sheetId="${i+1}" r:id="rId${i+1}"/>`;
    }).join("");
    put("xl/workbook.xml","spreadsheetml.sheet.main",`<workbook xmlns="${main}" xmlns:r="${office}"><bookViews><workbookView activeTab="0"/></bookViews><sheets>${sheets}</sheets></workbook>`);
    put("xl/styles.xml","spreadsheetml.styles",stylesheet());
    links.push(["styles","styles.xml"]);
    rel("xl/_rels/workbook.xml",links);
    rel("_rels/",[["officeDocument","xl/workbook.xml"]]);
    parts["[Content_Types].xml"]=`<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
      <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
      <Default Extension="xml" ContentType="application/xml"/>${overrides.join("")}</Types>`;
    return zip(parts);
  };
})();
