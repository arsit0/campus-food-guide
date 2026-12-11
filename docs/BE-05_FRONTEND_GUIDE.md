# BE-05 前端对接说明

接口：POST `/api/uploads/images`。使用当前用户 JWT 或管理员不透明 Token，Authorization 为 `Bearer <token>`。普通用户支持 restaurant_cover、dish_image、note_image；管理员仅前两项。每次一张图片；不传 user_id，不指定服务器路径。

```javascript
wx.uploadFile({
  url: API_BASE + '/api/uploads/images',
  filePath: localImagePath,
  name: 'file',
  header: { Authorization: 'Bearer ' + accessToken },
  formData: { purpose: 'dish_image' },
  success(res) {
    const body = JSON.parse(res.data);
    if (res.statusCode === 200) {
      // image_path 留给后续业务提交，url 仅用于预览。
      previewImage(body.data.url);
      rememberUploadedPath(body.data.image_path);
    } else {
      showUploadError(body.error.code, body.request_id);
    }
  }
});
```

不要手工设置 multipart Content-Type/boundary，交给上传 SDK。仅支持 JPEG、PNG、WebP；HEIC/HEIF 返回 415。文件名与客户端 MIME 不作为可信依据。服务端会验证完整图片、纠正 EXIF 方向，并在达到阈值时同格式重编码；size_bytes 是最终落盘大小。默认大小/像素/质量均为 provisional 配置，生产值由后端部署确定，前端提示应保持一致。

成功返回 data.image_path、url、mime_type、size_bytes，无新的业务对象 ID。图片仍是 temporary；上传成功不等于投稿/发布/正式管理已保存。后续业务必须由服务器校验 owner/purpose，不可跨账号复用临时图片。

401 按现有登录流程处理；403 不应无限重试；400 修正 purpose/字段；413 缩小文件后重新上传；415 改用支持的图片；500/网络中断允许用户重试。每次重试创建新 UUID，不提供幂等上传键；上一次成功但响应丢失的未引用图片在保留期后由清理 CLI 回收。

url 使用配置的 HTTPS 域名，生产需加入微信小程序 uploadFile 与图片访问域名白名单并实际设备验证。不能用客户端 Host 推导。UUID URL 持有者可读取；不要将 Token 放入 URL，不要宣称待审核图片私有。未修改小程序代码，未执行真实设备及生产域名联调。
