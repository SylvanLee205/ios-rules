// Source: https://github.com/fmz200/wool_scripts/blob/HEAD/Scripts/stay.js
let new_body = JSON.parse($response.body);
if (new_body.biz) {
  new_body.biz = Object.values(new_body.biz).filter(item => item["type"] !== "promoted");
}
$done({body: JSON.stringify(new_body)});