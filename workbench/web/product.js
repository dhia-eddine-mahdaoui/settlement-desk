import {file,input} from './inputs.js'
export const theme='stores',title='Daily settlement',table='Payout exceptions',columns=['Location / batch','Status','Expected and received'],start='Match sales to deposits',intro='Provide paired CSVs in Canadian dollars. Each batch is scoped to its store. Split bank deposits are combined before comparison. Replace both example files together.'
export function fields(root,d,change){
 file(root,'Order export · CSV',d,'orders',change);file(root,'Bank ledger · CSV',d,'bank',change)
 input(root,'Expected settlement days','number',d.settlement_days,v=>{d.settlement_days=v;change()})
}
export function stage(root,j,{el}){
 for(let [store,[sales,payout,exposure]] of Object.entries(j.result.stores)){
  let card=el(root,'div');el(card,'small',store);el(card,'strong','C$'+(payout/100).toFixed(2));let track=el(card,'div','','strip');el(track,'i').style.width=Math.min(100,Math.max(0,100*payout/(sales||1)))+'%'
  el(card,'p','Expected '+(sales/100).toFixed(2)+' · absolute gap '+(exposure/100).toFixed(2))
 }
}
export function inspect(root,row,j,{el}){
 if(!row.ledger)return
 el(root,'small','Source lines')
 let ul=el(root,'ol')
 for(let e of row.ledger)el(ul,'li',e.file+' #'+e.line+' · '+e.date+' · C$'+(e.net/100).toFixed(2))
}
