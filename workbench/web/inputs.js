export function input(parent,label,type,value,cb){
 let l=document.createElement('label');l.textContent=label;parent.append(l)
 let t=document.createElement('input');t.type=type;l.append(t)
 if(type!=='file')t.value=value
 t.onchange=async()=>{if(type==='file'&&!t.files.length)return;await cb(type==='file'?await t.files[0].text():type==='number'?Number(t.value):t.value)}
 return t
}
export function file(root,label,data,key,change){
 return input(root,label,'file','',async text=>{data[key]=text;change()})
}
