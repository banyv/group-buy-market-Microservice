package cn.bugstack.trigger.http;



// 代码导读：这个测试 Controller 提供本地联调用的小入口，方便模拟外部服务调用当前拼团接口。
import cn.bugstack.api.dto.NotifyRequestDTO;
import com.alibaba.fastjson.JSON;
import lombok.extern.slf4j.Slf4j;
import org.springframework.web.bind.annotation.*;

@Slf4j
@RestController()
@CrossOrigin("*")
@RequestMapping("/api/v1/test")
public class TestApiClientController {

    @RequestMapping(value = "group_buy_notify",method = RequestMethod.POST)
    public String groupBuyNotifyJob(@RequestBody NotifyRequestDTO notifyRequestDTO){
        log.info("模拟测试第三方服务接收并拼团回调{}", JSON.toJSONString(notifyRequestDTO));

        return "success";
    }



}
