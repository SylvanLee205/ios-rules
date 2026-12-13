// Source: https://github.com/ddgksf2013/Scripts/blob/HEAD/cupbox.js
var body = $response.body.replace(/<head>/, '<head><style>.mobile-nav, .model, .a4-box[class^="jsx-"], .cupfox, .swiper, .adsbygoogle {display:none!important} </style>');
$done({ body });
