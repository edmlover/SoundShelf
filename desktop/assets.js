const fs=require('fs')
const {Resvg}=require('@resvg/resvg-js')
const mark=new Resvg('<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><rect x="0" width="256" height="256" rx="67" fill="#ff643e"/><path d="M46 150l18-54m15 98 44-132m10 132 44-132m15 98 18-54" stroke-linecap="round" stroke="#17191d" stroke-width="23"/></svg>').render().asPng()
fs.writeFileSync('mark.png',mark)
const header=Buffer.from('00000100010000000000010020000000000016000000','hex')
header.writeUInt32LE(mark.length,14)
fs.writeFileSync('mark.ico',Buffer.concat([header,mark]))
for (const [pkg,asset,out] of [
 ['@fontsource-variable/manrope','files/manrope-latin-wght-normal.woff2','manrope.woff2'],
 ['@fontsource/ibm-plex-mono','files/ibm-plex-mono-latin-500-normal.woff2','mono.woff2'],
 ['lucide','dist/umd/lucide.min.js','icons.js']]){
 fs.copyFileSync('node_modules/'+pkg+'/'+asset,out)
 const license=fs.readdirSync('node_modules/'+pkg).find(n=>/^license/i.test(n))
 if(license)fs.copyFileSync('node_modules/'+pkg+'/'+license,out+'.LICENSE')
}
