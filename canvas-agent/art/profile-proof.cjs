const sharp = require("sharp");
const {profile} = require("../ui/profile.js");
const {profilePose} = require("../ui/kinematics.js");
const { mkdirSync } = require("node:fs");
const { join } = require("node:path");
async function proof() {
  const names = ["walk", "run", "pushup", "squat", "lunge", "kneel", "kick", "situp"];
  const frames = [];
  const width = 216, height = 222;
  for (const [i,name] of names.entries()) {
    const times = i < 2 ? [0,.07,.135,.21,.29,.4] : [0,.22,.36,.5,.72,.88];
    for (const [j,t] of times.entries()) {
      const input = await sharp(Buffer.from(profile(profilePose(name,t)))).resize(width).png().toBuffer();
      frames.push({input, left:j*width, top:i*height});
    }
  }
  mkdirSync(join(__dirname,"outputs"),{recursive:true});
  await sharp({ create:{width:width*6,height:height*names.length,channels:3,background:"#232934"} })
    .composite(frames).png().toFile(join(__dirname,"outputs","profile-poses.png"));
}
proof().catch(e => {console.error(e);process.exitCode=1});
