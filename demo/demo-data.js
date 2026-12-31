// MUDRA_DEMO_DATA: invented students for the TEST app only.
// This file is outside public/ on purpose. tools/build.sh copies it into the TEST build and stops a PROD build that contains it.
// Every id starts with "demo-", so the live app can recognise and refuse a backup made from it.
// Phone numbers start with 1, which no Indian mobile number does, so a reminder can never reach a real person.
const pad = n => String(n).padStart(2, '0');
const ymd = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const parse = s => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d || 1); };
const addMonth = (m, n) => { const d = parse(m + '-01'); d.setMonth(d.getMonth() + n); return ymd(d).slice(0, 7); };

export function demoData(today) {
  // same picture on every load: a small seeded generator instead of Math.random
  let seed = 20261231; const rnd = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
  const now = today.slice(0, 7), M = n => addMonth(now, n), day = +today.slice(8);
  const back = n => { const d = parse(today); d.setDate(d.getDate() - n); return ymd(d); };

  const batches = [
    { id: 'demo-b1', name: 'Beginners', days: [1, 4], time: '4:30 pm' },
    { id: 'demo-b2', name: 'Juniors', days: [2, 6], time: '5:30 pm' },
    { id: 'demo-b3', name: 'Seniors', days: [3, 5], time: '6:30 pm' },
    { id: 'demo-b4', name: 'Sunday adults', days: [0], time: '10:00 am' },
  ];
  // name, batch, fee, months ago joined, extra. owes: number of latest finished months not paid
  const list = [
    ['Ananya Rao', 1, 1000, 8], ['Diya Menon', 1, 1000, 8], ['Ishita Reddy', 1, 1000, 6, { nophone: 1 }], ['Kavya Nair', 1, 1000, 6, { owes: 1 }],
    ['Meera Pillai', 1, 1000, 5], ['Om', 1, 1000, 4], ['Zoya Rahman', 1, 1000, 3, { owes: 2 }], ['Ritika Das', 1, 1000, 0],
    ['Sneha Varma', 2, 1200, 8], ['Lakshmi Iyer', 2, 1200, 8, { owes: 3 }], ['Priya Krishnan', 2, 1200, 7], ['Tara Joshi', 2, 1200, 7, { waive: 1 }],
    ['Nila Thomas', 2, 1200, 5], ['Pooja Shetty', 2, 1200, 5], ['Devika Raman', 2, 1200, 4, { late: 1 }], ['Saanvi Kulkarni', 2, 1200, 2],
    ['Vaidehi Subramaniam Chidambaram', 3, 1500, 8], ['Maya Fernandes', 3, 1500, 8], ['Aditi Ghosh', 3, 1500, 8, { owes: 1 }], ['Rhea Mathew', 3, 1500, 7],
    ['Ira Banerjee', 3, 1500, 6, { away: 1 }], ['Keerthana Prabhu', 3, 1500, 6], ['Mythili Rangan', 3, 0, 6, { note: 'Scholarship' }], ['Hridya Paul', 3, 1500, 5, { left: 2 }],
    ['Sunita Bhat', 4, 800, 7], ['Farah Khan', 4, 800, 5], ['Leela Dsouza', 4, 800, 4], ['Rekha Mohan', 4, 800, 4, { left: 1 }],
  ];
  const students = [], payments = [], attendance = {}, off = {}, makeup = {};
  const extra = {};
  list.forEach(([name, b, fee, ago, x = {}], i) => {
    const s = { id: `demo-s${i + 1}`, name, phone: x.nophone ? '' : `10000000${pad(i + 1)}`, batchId: `demo-b${b}`, fee, joined: ago ? `${M(-ago)}-01` : back(Math.min(4, day - 1)), notes: x.note || '', active: !x.left };
    if (x.left) s.left = `${M(-x.left)}-20`;
    if (x.away) s.breaks = [{ from: `${M(-4)}-10`, to: `${M(-2)}-02` }];
    if (x.waive) s.waived = [M(-1)];
    students.push(s); extra[s.id] = { ago, ...x };
  });

  const pay = (s, m, date) => payments.push({ id: `demo-p${payments.length + 1}`, studentId: s.id, month: m, amount: s.fee, date, mode: ['UPI', 'UPI', 'Cash'][payments.length % 3] });
  students.forEach((s, i) => {
    const x = extra[s.id]; if (!s.fee || !x.ago) return;
    for (let m = M(-x.ago); m < now; m = addMonth(m, 1)) {
      if (s.left && m > s.left.slice(0, 7)) continue;
      if (x.away && m === M(-3)) continue;
      if ((s.waived || []).includes(m)) continue;
      if (x.owes && m >= M(-x.owes)) continue;
      if (x.late && m === M(-1)) { pay(s, m, back(0)); continue; }     // last month's fee, received this month
      pay(s, m, `${m}-${pad(3 + (i * 5 + +m.slice(5)) % 14)}`);
    }
    // this month: about two in three have paid, or a few early ones if the month has just begun
    if (s.active && !x.owes && !x.late && i % 3 !== 0) { const d = 2 + (i * 4) % 13; if (d <= day) pay(s, now, `${now}-${pad(d)}`); else if (i % 6 === 1) pay(s, now, back(0)); }
  });

  batches.forEach((b, bi) => {
    let seen = 0;
    for (let n = 0; n < 125; n++) {
      const date = back(n); if (!b.days.includes(parse(date).getDay())) continue;
      const key = `${date}|${b.id}`; seen++;
      if (n && seen === 3 + bi) continue;                               // a class nobody marked
      if (seen === 6 + bi) { off[key] = ['Holiday', 'Teacher away', 'Rain', 'Hall not free'][bi]; continue; }
      const roster = students.filter(s => s.batchId === b.id && s.joined <= date && !(s.left && date > s.left) && !(s.breaks || []).some(k => date > k.from && date < k.to));
      attendance[key] = roster.filter((s, i) => (seen === 2 && i > 0) || rnd() < (i % 5 === 3 ? .55 : .9)).map(s => s.id);
      if (seen === 4 && bi < 2) { const miss = roster.find(s => !attendance[key].includes(s.id)); if (miss) makeup[key] = { [miss.id]: { on: back(Math.max(0, n - 3)) } }; }
    }
  });
  return { batches, students, payments, attendance, off, makeup };
}
