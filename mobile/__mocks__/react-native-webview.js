// Jest: yerel WebView modülü yok; boş görünüm yeterli.
const React = require('react');
const { View } = require('react-native');
const WebView = React.forwardRef((props, ref) => React.createElement(View, { ref, testID: props.testID }));
module.exports = { WebView, default: WebView };
