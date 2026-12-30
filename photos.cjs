const sharp = require('sharp');
const path = require('node:path');
const assert = require('node:assert/strict');

// Четыре столбца. Порядок соответствует постоянным ID базового каталога, не выдаче поиска.
const sources = [
  ['base', 4, [0,1,2,3,4,5,6,7]],
  ['combos', 2, [0,1,2,3]],
  ['base', 4, [9]],
  ['repairs', 3, [4,5]],
  ['base', 4, [10]],
  ['repairs', 3, [6,7,8]],
  ['lashes', 2, [0,1,2,3]],
  ['brows', 3, [0,1,2,3,4,5,6,7,8]],
];
const size = 224;
async function catalogue(folder) {
  const tiles = [];
  for (const [sheet, cols, ids] of sources) {
    const file = path.join(folder, sheet + '.png');
    const {width, height} = await sharp(file).metadata();
    assert.equal(width, height);
    const step = width / cols;
    const edge = Math.floor(step) - 10;
    for (const id of ids) {
      const left = Math.round(id % cols * step) + 5;
      const top = Math.round(Math.floor(id / cols) * step) + 5;
      const input = await sharp(file).extract({left, top, width:edge, height:edge})
        .resize(size, size).png().toBuffer();
      tiles.push({input, left: tiles.length % 4 * size, top: Math.floor(tiles.length / 4) * size});
    }
  }
  assert.equal(tiles.length, 32);
  const create = {width: size * 4, height: size * 8, channels: 3, background: '#fff'};
  await sharp({create}).composite(tiles).webp({quality:86}).toFile('public/bloom-services.webp');
}
catalogue(process.argv[2] || 'media/source');
