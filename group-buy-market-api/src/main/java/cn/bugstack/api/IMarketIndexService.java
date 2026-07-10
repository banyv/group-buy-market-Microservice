package cn.bugstack.api;



// 代码导读：这个 API 接口定义对外暴露的能力，Controller 按它实现，调用方按它传参。
import cn.bugstack.api.dto.GoodsMarketRequestDTO;
import cn.bugstack.api.dto.GoodsMarketResponseDTO;
import cn.bugstack.api.response.Response;

public interface IMarketIndexService {



    Response<GoodsMarketResponseDTO> queryGroupBuyMarketConfig(GoodsMarketRequestDTO requestDTO);




}
