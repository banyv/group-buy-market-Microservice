package cn.bugstack.infrastructure.gateway;


import cn.bugstack.types.enums.ResponseCode;
import cn.bugstack.types.exception.AppException;
import lombok.extern.slf4j.Slf4j;
import okhttp3.*;
import org.springframework.stereotype.Service;


import javax.annotation.Resource;

@Slf4j
@Service
public class GroupBuyNotifyService {
    @Resource
    private OkHttpClient okHttpClient;


    public String groupBuyNotify(String apiUrl,String notifyRequestDTOJson)throws Exception{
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
