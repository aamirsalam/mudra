// Small set the end-to-end tests are written against (served as demo-data.js by tests/e2e.py). Names are invented.
const pad=n=>String(n).padStart(2,'0');
const ymd=d=>d.getFullYear()+'-'+pad(d.getMonth()+1)+'-'+pad(d.getDate());
const parse=s=>{const [y,m,d]=s.split('-').map(Number);return new Date(y,m-1,d||1)};
const addMonth=(m,n)=>{const d=parse(m+'-01');d.setMonth(d.getMonth()+n);return ymd(d).slice(0,7)};
const uid=()=>Date.now().toString(36)+Math.random().toString(36).slice(2,7);
const firstMonth=s=>s.joined.slice(0,7);
export function demoData(today){
  const state={},thisMonth=today.slice(0,7);
  const b1={id:uid(),name:'Beginners',days:[1,4],time:'5:00 – 6:00 pm'}, b2={id:uid(),name:'Seniors',days:[3,6],time:'6:00 – 7:30 pm'};
  const start=addMonth(thisMonth,-3)+'-01';
  const mk=(name,b,phone,joined)=>({id:uid(),name,phone,batchId:b.id,fee:1000,joined:joined||start,notes:'',active:true});
  const st=[mk('Ananya Rao',b1,'9876500001'),mk('Diya Menon',b1,'9876500002'),mk('Ishita Reddy',b1,''),mk('Kavya Nair',b1,'9876500004'),mk('Meera Pillai',b1,'9876500005'),
    mk('Sneha Varma',b2,'9876500006'),mk('Lakshmi Iyer',b2,'9876500007'),mk('Priya Krishnan',b2,''),mk('Tara Joshi',b2,'9876500009',thisMonth+'-'+pad(Math.min(20,parse(today).getDate())))];
  state.batches=[b1,b2];state.students=st;state.attendance={};state.off={};state.makeup={};state.payments=[];
  let skipped=false;
  const days=[];for(let d=parse(addMonth(thisMonth,-2)+'-01');ymd(d)<=today;d.setDate(d.getDate()+1))days.push(new Date(d));
  days.reverse().forEach(d=>{const s=ymd(d);[b1,b2].forEach(b=>{if(!b.days.includes(d.getDay()))return;
    if(b===b2&&!skipped&&s<today){skipped=true;return}
    state.attendance[s+'|'+b.id]=st.filter(x=>x.batchId===b.id&&x.joined<=s&&Math.random()<.85).map(x=>x.id)})});
  st.forEach((s,i)=>{for(let m=firstMonth(s);m<=thisMonth;m=addMonth(m,1)){
    if(i===3&&m>=addMonth(thisMonth,-1))continue;
    if(m===thisMonth&&i%3===0)continue;
    state.payments.push({id:uid(),studentId:s.id,month:m,amount:s.fee,date:m+'-'+pad(5+i%8),mode:i%2?'Cash':'UPI'})}});
  return state;
}
