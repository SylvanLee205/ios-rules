// Source: https://github.com/ddgksf2013/Scripts/blob/HEAD/18comic.js
/* 公众号墨鱼手记 crated by ddgksf2013 on 2022-05-28 */
var body = $response.body
    .replace(/<head>/, '<head><link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/ddgksf2013/Html/18comic.css" type="text/css">');
$done({ body });
