// 未来由服务层调用。当前演示数据无需发起请求。
function request({ baseUrl, path, method = 'GET', data }) {
  return new Promise((resolve, reject) => {
    wx.request({
      url: baseUrl + path,
      method,
      data,
      success(response) {
        if (response.statusCode >= 200 && response.statusCode < 300) {
          resolve(response.data)
        } else {
          reject(new Error('HTTP ' + response.statusCode))
        }
      },
      fail: reject
    })
  })
}

module.exports = { request }
