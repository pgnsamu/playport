const params = new URLSearchParams(location.search);
if (params.get('clusterOnly') === '1') {
  void import('./cluster');
} else {
  void import('./main');
}
