const sharp = require("sharp"), fs = require("node:fs");
(async()=>{
  const [hero,welcome] = process.argv.slice(2);
  await sharp(hero).resize(1920).webp({quality:88}).toFile("public/peonies.webp");
  await sharp(welcome).resize(1440).jpeg({quality:88}).toFile("public/bloom.jpg");
  for (const [dir,file] of [
    ["@fontsource-variable/manrope","manrope-LANG-wght-normal"],
    ["@fontsource/cormorant-garamond","cormorant-garamond-LANG-500-normal"]
  ]) {
    for(const lang of ["latin","cyrillic"]){
      const f=file.replace("LANG",lang)+".woff2";
      fs.copyFileSync("node_modules/"+dir+"/files/"+f,"public/"+f);
    }
    fs.copyFileSync("node_modules/"+dir+"/LICENSE","public/"+dir.split("/")[1]+".txt");
  }
})();
