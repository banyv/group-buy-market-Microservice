package cn.bugstack.api;


// 代码导读：这个 API 接口定义对外暴露的能力，Controller 按它实现，调用方按它传参。
import cn.bugstack.api.dto.CreatePayRequestDTO;
import cn.bugstack.api.dto.NotifyRequestDTO;
import cn.bugstack.api.dto.QueryOrderListRequestDTO;
import cn.bugstack.api.dto.QueryOrderListResponseDTO;
import cn.bugstack.api.dto.RefundOrderRequestDTO;
import cn.bugstack.api.dto.RefundOrderResponseDTO;
import cn.bugstack.api.response.Response;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestMethod;

public interface IPayService {

    Response<String> createPayOrder(CreatePayRequestDTO createPayRequestDTO);

    @RequestMapping(value = "group_buy_notify", method = RequestMethod.POST)
    String groupBuyNotify(@RequestBody NotifyRequestDTO requestDTO);

    Response<QueryOrderListResponseDTO> queryUserOrderList(QueryOrderListRequestDTO requestDTO);

    Response<RefundOrderResponseDTO> refundOrder(RefundOrderRequestDTO requestDTO);
}
