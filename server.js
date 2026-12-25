const express = require('express');
const cors = require('cors');
const fs = require('fs');
const app = express();
app.use(cors());
app.use(express.json());

const ADMIN_ID = 8788525424;
const DB_FILE = './db.json';
let db = { users: {} };
if (fs.existsSync(DB_FILE)) { try { db = JSON.parse(fs.readFileSync(DB_FILE)); } catch(e){} }
function save(){ fs.writeFileSync(DB_FILE, JSON.stringify(db)); }

function getUser(req){
  const initData = req.headers['x-telegram-init-data'] || "";
  if(!initData) return { id: 1, first_name: "Test User" };
  try{
    const params = new URLSearchParams(initData);
    const userStr = params.get('user');
    if(userStr) return JSON.parse(userStr);
  }catch(e){}
  return null;
}
function getOrCreateUser(tgUser, refId){
  if(!db.users[tgUser.id]){
    db.users[tgUser.id] = {
      id: tgUser.id,
      first_name: tgUser.first_name || "User",
      username: tgUser.username || "",
      balance: 0,
      referrals: 0,
      last_checkin: "",
      mining: { active: false, start_time: 0, duration: 3600000, reward: 20 }
    };
    if(refId && db.users[refId] && Number(refId) !== Number(tgUser.id)){
      db.users[refId].balance += 10;
      db.users[refId].referrals += 1;
    }
    save();
  }
  return db.users[tgUser.id];
}

app.get('/api/me', (req,res)=>{
  const tgUser = getUser(req);
  if(!tgUser) return res.status(401).json({error:"Open through Telegram"});
  const startParam = req.query.start || "";
  const u = getOrCreateUser(tgUser, startParam);
  const botUsername = process.env.BOT_USERNAME || "CeyaMiningBot";
  res.json({
    balance: u.balance,
    referrals: u.referrals,
    referral_link: `https://t.me/${botUsername}?start=${u.id}`
  });
});

app.post('/api/checkin', (req,res)=>{
  const tgUser = getUser(req);
  if(!tgUser) return res.status(401).json({error:"Open through Telegram"});
  const u = getOrCreateUser(tgUser);
  const today = new Date().toDateString();
  if(u.last_checkin === today) return res.status(400).json({error:"Wamaze gufata uyu munsi! Garuka ejo."});
  u.balance += 5;
  u.last_checkin = today;
  save();
  res.json({message:"Wabonye +5 CEYA Points!", balance: u.balance});
});

app.get('/api/mining/status', (req,res)=>{
  const tgUser = getUser(req);
  if(!tgUser) return res.status(401).json({error:"Open through Telegram"});
  const u = getOrCreateUser(tgUser);
  if(!u.mining.active) return res.json({active:false, message:"Nta mining ikora. Kanda START MINING.", progress:0, remaining_time:"No active mining session"});
  const elapsed = Date.now() - u.mining.start_time;
  const progress = Math.min(100, (elapsed / u.mining.duration)*100);
  if(elapsed >= u.mining.duration){
    u.mining.active = false;
    u.balance += u.mining.reward;
    save();
    return res.json({active:false, message:`Mining yarangiye! Wabonye +${u.mining.reward} Points!`, progress:100, remaining_time:"Finished"});
  }
  const remain = Math.ceil((u.mining.duration - elapsed)/1000);
  const m = Math.floor(remain/60); const s = remain%60;
  res.json({active:true, message:"Mining irimo gukora...", progress, remaining_time:`${m}m ${s}s zisigaye`});
});

app.post('/api/mining/start', (req,res)=>{
  const tgUser = getUser(req);
  if(!tgUser) return res.status(401).json({error:"Open through Telegram"});
  const u = getOrCreateUser(tgUser);
  if(u.mining.active) return res.status(400).json({error:"Mining isanzwe ikora!"});
  u.mining = { active:true, start_time: Date.now(), duration: 3600000, reward: 20 };
  save();
  res.json({message:"Mining yatangiye! Izarangira mu isaha 1 - uzabona +20 Points"});
});

app.get('/api/leaderboard', (req,res)=>{
  const users = Object.values(db.users).sort((a,b)=>b.balance-a.balance).slice(0,10);
  res.json({users});
});

app.get('/api/admin/stats', (req,res)=>{
  const tgUser = getUser(req);
  if(!tgUser || Number(tgUser.id) !== ADMIN_ID) return res.status(403).json({error:"Not admin"});
  const all = Object.values(db.users);
  const today = new Date().toDateString();
  res.json({
    total_users: all.length,
    today_users: all.filter(u=>u.last_checkin===today).length,
    total_referrals: all.reduce((s,u)=>s+u.referrals,0),
    total_points: all.reduce((s,u)=>s+u.balance,0),
    today_checkins: all.filter(u=>u.last_checkin===today).length
  });
});
