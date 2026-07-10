package cn.bugstack.infrastructure.gateway;



// 代码导读：这个网关类负责调用外部 HTTP/RPC 服务，把远程接口细节封装在基础设施层。
import cn.bugstack.types.enums.ResponseCode;
import cn.bugstack.types.exception.AppException;
import lombok.extern.slf4j.Slf4j;
import okhttp3.*;
import org.springframework.stereotype.Service;


import javax.annotation.Resource;


// 第 5 层：两条路的具体执行
// 路A：HTTP 回调 —— GroupBuyNotifyService




@Slf4j
@Service
public class GroupBuyNotifyService {
    @Resource
    private OkHttpClient okHttpClient;

// 回调失败 → 返回 "500" → TradeTaskService 把它标记为 status=2（重试）→ 定时任务下次扫到重新执行。
    public String groupBuyNotify(String apiUrl,String notifyRequestDTOJson)throws Exception{
       // 组装 HTTP POST 请求
        try {
            MediaType mediaType = MediaType.parse("application/json");
            RequestBody body = RequestBody.create(mediaType, notifyRequestDTOJson);
            Request request = new Request.Builder()
                    .url(apiUrl)
                    .post(body)
                    .addHeader("Content-Type", "application/json")
                    .build();
            Response response = okHttpClient.newCall(request).execute();

            return response.body().string();


        }catch (Exception e){
            throw new AppException(ResponseCode.HTTP_EXCEPTION);

        }
    }


}
