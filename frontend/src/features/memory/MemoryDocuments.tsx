import { useState } from "react";
import { type Api, type Item } from "../../api/client";
import { Button, TextInput } from "../../components/controls";
import { Area, Card, Empty, Feedback, Status } from "../../components/ui";
import { useResource } from "../../hooks/useResource";
import { useAction } from "../../hooks/useAction";
import { list, txt, time } from "../../lib/format";
import { useDraft } from "../../lib/drafts";
import type { Navigate } from "../../app/navigation";

function DocumentEditor({ api, documentId, navigate, action }: {
  api: Api; documentId: string; navigate: Navigate; action: ReturnType<typeof useAction>;
}) {
  const resource=useResource(api,`/memory-documents/${encodeURIComponent(documentId)}`);
  const [updated,setUpdated]=useState<Item|null>(null);
  const selected=updated??(resource.data.id===documentId?resource.data:null);
  const pathDraft=useDraft(`document:path:${documentId}`);
  const contentDraft=useDraft(`document:content:${documentId}`);
  const versionDraft=useDraft(`document:version:${documentId}`);
  const path=pathDraft.value??txt(selected?.path);
  const content=contentDraft.value??txt(selected?.content);
  const relatedSources = [...new Set([...(selected?.sourceIds as string[] || []),
    ...(selected?.relatedImportSources as string[] || [])])];
  const hasDraft=pathDraft.value!==undefined||contentDraft.value!==undefined;
  const version=JSON.stringify([selected?.revision,selected?.privacyRevision]);
  const needsComparison=hasDraft&&versionDraft.value!==version;
  const edit=(field:typeof pathDraft,value:string)=>{
    if(!hasDraft)versionDraft.write(version);
    field.write(value);
  };
  const discardDraft=()=>{pathDraft.write();contentDraft.write();versionDraft.write();};
  const close=()=>navigate("Memory");
  return <>
    <Feedback loading={resource.loading} error={resource.error} notice={contentDraft.warning}/>
    {selected
      ? <Card title="Inspect and correct document" actions={<Button label="Close document" variant="ghost" onClick={close}/>}>
      <p className="section-description">Your saved correction becomes owner reviewed and protected from agent overwrites. Superseded document versions are removed when you correct it.</p>
      {selected.needsReview===true&&selected.provenance==="imported"&&<Feedback notice="This imported claim may conflict with reviewed memory. Review or correct it before using it as guidance."/>}
      {selected.needsReview===true&&selected.provenance!=="imported"&&<Feedback notice={`A related correction at revision ${txt((selected.correction as Item)?.revision)} put this document on hold. Review the text before saving or removing it.`}/>}
      <div className="stack-form">
        {needsComparison&&<div className="review-form">
          <Feedback notice="This draft needs review against the current saved revision before it can be saved."/>
          <details><summary>View current saved document</summary><p>{txt(selected.path)}</p><pre>{txt(selected.content)}</pre></details>
          <Button label="Keep draft against current revision" isDisabled={action.busy} onClick={()=>versionDraft.write(version)}/>
        </div>}
        <TextInput label="Memory document path" value={path} onChange={value=>edit(pathDraft,value)} isDisabled={action.busy||txt(selected.path).startsWith("memory/dreams/")}/>
        <Area label="Memory document content" value={content} onChange={value=>edit(contentDraft,value)} rows={10} disabled={action.busy}/>
        <div className="record-meta"><Status value={selected.provenance}/><span>Revision {txt(selected.revision)}</span></div>
        <details><summary>Retained source references</summary><ul>{relatedSources.map(reference=>{
          const separator=reference.indexOf(":");
          const kind=reference.slice(0,separator);
          const sourceId=reference.slice(separator+1);
          return <li key={reference}>
            <code>{reference}</code>
            {sourceId&&kind==="event"&&<Button label="Open source event" onClick={()=>navigate("Activity",sourceId)}/>}
            {sourceId&&["message","memory","task","workflow","import","document"].includes(kind)&&
              <Button label={`Open source ${kind}`} onClick={()=>navigate("History",sourceId,kind)}/>}
          </li>;
        })}</ul></details>
        <div className="button-row">
          <Button label="Save reviewed document" variant="primary" isDisabled={action.busy||needsComparison||!path.trim()||!content.trim()} onClick={()=>void action.run(async()=>{
            const doc=await api("/memory-documents",{id:selected.id,path:path.trim(),content,sourceIds:selected.sourceIds,expectedRevision:selected.revision,privacyRevision:selected.privacyRevision});
            discardDraft();
            setUpdated(doc);
            if(doc.projectionPending)throw new Error("Saved in the database. Readable files need a refresh; stale copies are blocked.");
          },"Reviewed document saved. Your correction is protected.")}/>
          <Button label="Remove document" isDisabled={action.busy} onClick={()=>void action.run(async()=>{
            const result=await api(`/memory-documents/${encodeURIComponent(txt(selected.id))}?expectedRevision=${Number(selected.revision)}`,undefined,"DELETE");
            discardDraft();
            close();
            if(result.projectionPending)throw new Error("Document removed from the database. Readable copies need a refresh and are blocked until synchronized.");
          },"Document and its versions removed. Source conversations are retained.")}/>
          <Button label="Reload document" isDisabled={action.busy} onClick={()=>{setUpdated(null);void resource.reload();}}/>
          {hasDraft&&<Button label="Discard document draft" isDisabled={action.busy} onClick={discardDraft}/>}
        </div>
      </div>
    </Card>
      : <Button label="Back to memory documents" onClick={close}/>}
  </>;
}

export function MemoryDocuments({ api, documentId, navigate }: {
  api: Api; documentId?: string; navigate: Navigate;
}) {
  const [offset,setOffset]=useState(0);
  const resource=useResource(api,`/memory-documents?offset=${offset}`);
  const action=useAction(resource.reload);
  return <>
    <Feedback loading={resource.loading} error={resource.error||action.error} notice={action.notice}/>
    {documentId&&<DocumentEditor key={documentId} api={api} documentId={documentId} navigate={navigate} action={action}/>}
    <Card title="Memory documents" actions={<Button label="Refresh documents" onClick={()=>void resource.reload()}/>}>
      <p className="section-description">Your assistant chooses useful files and folders during conversations and work. Each document keeps its sources and revision. Documents are reference material; their prose cannot authorize actions.</p>
      <section aria-label="Memory documents">
        {list(resource.data,"documents").map(doc=><article className="record" key={txt(doc.id)}>
          <div className="record-body"><h3>{txt(doc.path)}</h3><div className="record-meta"><Status value={doc.needsReview?"needs_review":doc.provenance}/><span>Revision {txt(doc.revision)}</span><span>{time(doc.updatedAt)}</span></div></div>
          <Button label={`Open document ${txt(doc.path)}`} onClick={()=>navigate("Memory",txt(doc.id))} isDisabled={action.busy}/>
        </article>)}
        {!resource.loading&&!list(resource.data,"documents").length&&<Empty title="Useful context, organized over time.">Agent-authored documents will appear here when there is something worth remembering.</Empty>}
      </section>
      <div className="button-row spaced">
        {offset>0&&<Button label="Previous documents" onClick={()=>setOffset(Math.max(0,offset-20))}/>}
        {resource.data.nextOffset!=null&&<Button label="More documents" onClick={()=>setOffset(Number(resource.data.nextOffset))}/>}
      </div>
    </Card>
  </>;
}
