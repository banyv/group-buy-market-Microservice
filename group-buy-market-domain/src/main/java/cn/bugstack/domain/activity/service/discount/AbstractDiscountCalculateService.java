package cn.bugstack.domain.activity.service.discount;


// 代码导读：这个折扣计算类负责把营销规则换算成最终支付价，是试算链路里的价格计算部分。
import cn.bugstack.domain.activity.adapter.repository.IActivityRepository;
import cn.bugstack.domain.activity.model.valobj.DiscountTypeEnum;
import cn.bugstack.domain.activity.model.valobj.GroupBuyActivityDiscountVO;
import lombok.extern.slf4j.Slf4j;

import javax.annotation.Resource;
import java.math.BigDecimal;


@Slf4j
public abstract class AbstractDiscountCalculateService  implements IDiscountCalculateService {


    @Resource
    protected IActivityRepository repository;


    @Override
    public BigDecimal calculate(String userId, BigDecimal originalPrice, GroupBuyActivityDiscountVO.GroupBuyDiscount groupBuyDiscount) {
       if(DiscountTypeEnum.TAG.equals(groupBuyDiscount.getDiscountType())){
          boolean isCrowdRange =  filterTagId(userId,groupBuyDiscount.getTagId());
          if(!isCrowdRange) {

              log.info("折扣优惠计算拦截 userId:{}",userId);

              return originalPrice;
          }
       }


        return doCalculate(originalPrice, groupBuyDiscount);
    }




    private boolean filterTagId(String userId, String tagId) {
        return repository.isTagCrowdRange(tagId, userId);


    }

    protected abstract BigDecimal doCalculate(BigDecimal originalPrice, GroupBuyActivityDiscountVO.GroupBuyDiscount groupBuyDiscount);

}
