package cn.bugstack.domain.activity.service.trial.node;


// 代码导读：这个节点属于首页试算策略树，负责试算链路中的一关，通过上下文把结果传给下一个节点。
import cn.bugstack.domain.activity.model.entity.MarketProductEntity;
import cn.bugstack.domain.activity.model.entity.TrialBalanceEntity;
import cn.bugstack.domain.activity.model.valobj.GroupBuyActivityDiscountVO;
import cn.bugstack.domain.activity.model.valobj.SkuVO;
import cn.bugstack.domain.activity.service.discount.IDiscountCalculateService;
import cn.bugstack.domain.activity.service.trial.AbstractGroupBuyMarketSupport;
import cn.bugstack.domain.activity.service.trial.factory.DefaultActivityStrategyFactory;
import cn.bugstack.domain.activity.service.trial.thread.QueryGroupBuyActivityDiscountVOThreadTask;
import cn.bugstack.domain.activity.service.trial.thread.QuerySkuVOFromDBThreadTask;
import cn.bugstack.types.enums.ResponseCode;
import cn.bugstack.types.exception.AppException;
import cn.bugstack.wrench.design.framework.tree.StrategyHandler;
import com.alibaba.fastjson.JSON;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import javax.annotation.Resource;
import java.math.BigDecimal;
import java.util.Map;
import java.util.concurrent.*;

/**
 * @author Fuzhengwei bugstack.cn @小傅哥
 * @description 营销优惠节点
 * @create 2024-12-14 14:30
 * 这是整个试算最核心的节点，做了三件事：
 * 并行查数据 → 选折扣计算器 → 算价格。
 */


// 延伸知识点 4：MarketNode 里用的"策略模式"

// discountCalculateServiceMap 里的 key 是 Spring Bean 名：
// "ZJ" → ZJCalculateService  （直减，@Service("ZJ")）
// "MJ" → MJCalculateService  （满减，@Service("MJ")）
// "ZK" → ZKCalculateService  （折扣，@Service("ZK")）
// "N"  → NCalculateService   （N元购，@Service("N")）


@Slf4j
@Service
public class MarketNode extends AbstractGroupBuyMarketSupport<MarketProductEntity, DefaultActivityStrategyFactory.DynamicContext, TrialBalanceEntity> {

    @Resource
    private ThreadPoolExecutor threadPoolExecutor;
    @Resource
    private EndNode endNode;

    @Resource
    private ErrorNode errorNode;

    @Resource
    private Map<String, IDiscountCalculateService> discountCalculateServiceMap;
//      ↑ Spring 自动把所有 IDiscountCalculateService 的实现类注入这个 Map
//        key = Bean 名（"ZJ"、"MJ"、"ZK"、"N"）
//        value = 对应的计算器实例
    @Resource
    private TagNode tagNode;




// ===== 步骤 A：multiThread —— 并行加载数据 =====
    @Override
    protected void multiThread(MarketProductEntity requestParameter, DefaultActivityStrategyFactory.DynamicContext dynamicContext) throws ExecutionException, InterruptedException, TimeoutException {
        // 异步查询活动配置
           // 线程 1：查活动折扣
        QueryGroupBuyActivityDiscountVOThreadTask queryGroupBuyActivityDiscountVOThreadTask = new QueryGroupBuyActivityDiscountVOThreadTask(requestParameter.getSource(), requestParameter.getChannel(), requestParameter.getGoodsId(),repository);
        FutureTask<GroupBuyActivityDiscountVO> groupBuyActivityDiscountVOFutureTask = new FutureTask<>(queryGroupBuyActivityDiscountVOThreadTask);
        threadPoolExecutor.execute(groupBuyActivityDiscountVOFutureTask);


        // 线程 2：查商品 SKU
        // 异步查询商品信息 - 在实际生产中，商品有同步库或者调用接口查询。这里暂时使用DB方式查询。
        QuerySkuVOFromDBThreadTask querySkuVOFromDBThreadTask = new QuerySkuVOFromDBThreadTask(requestParameter.getGoodsId(), repository);
        FutureTask<SkuVO> skuVOFutureTask = new FutureTask<>(querySkuVOFromDBThreadTask);
        threadPoolExecutor.execute(skuVOFutureTask);

        // 写入上下文 - 对于一些复杂场景，获取数据的操作，有时候会在下N个节点获取，这样前置查询数据，可以提高接口响应效率
        // 等两个线程都跑完，结果放进上下文
        dynamicContext.setGroupBuyActivityDiscountVO(groupBuyActivityDiscountVOFutureTask.get(timeout, TimeUnit.MINUTES));
        dynamicContext.setSkuVO(skuVOFutureTask.get(timeout, TimeUnit.MINUTES));

        log.info("拼团商品查询试算服务-MarketNode userId:{} 异步线程加载数据「GroupBuyActivityDiscountVO、SkuVO」完成", requestParameter.getUserId());
    }


// ===== 步骤 B：doApply —— 选折扣计算器 + 算价格 ====
    @Override
    public TrialBalanceEntity doApply(MarketProductEntity requestParameter, DefaultActivityStrategyFactory.DynamicContext dynamicContext) throws Exception {
        log.info("拼团商品查询试算服务-MarketNode userId:{} requestParameter:{}", requestParameter.getUserId(), JSON.toJSONString(requestParameter));

        // 从上下文取出并行查回来的数据
        GroupBuyActivityDiscountVO groupBuyActivityDiscountVO = dynamicContext.getGroupBuyActivityDiscountVO();

        // 数据不完整 → 走 ErrorNode
        if(null == groupBuyActivityDiscountVO){
            return router(requestParameter, dynamicContext);
        }

        GroupBuyActivityDiscountVO.GroupBuyDiscount groupBuyDiscount = groupBuyActivityDiscountVO.getGroupBuyDiscount();
        SkuVO skuVO = dynamicContext.getSkuVO();
        if(null == groupBuyDiscount || null == skuVO){
            return router(requestParameter, dynamicContext);
        }

        // todo xfg 拼团优惠试算
        // ★ 策略模式：按 marketPlan 从 Map 里找对应的折扣计算器
        // discount.getMarketPlan() 的值是 "ZJ" / "MJ" / "ZK" / "N"
        IDiscountCalculateService discountCalculateService = discountCalculateServiceMap.get(groupBuyDiscount.getMarketPlan());

        if(null == discountCalculateService){
            throw new AppException(ResponseCode.E0001.getCode(),ResponseCode.E0001.getInfo());
        }

          // ★ 真正算钱
        BigDecimal payPrice = discountCalculateService.calculate(requestParameter.getUserId(), skuVO.getOriginalPrice(), groupBuyDiscount);
        // 优惠金额 = 原价 - 实付
        dynamicContext.setDeductionPrice(skuVO.getOriginalPrice().subtract(payPrice));
        dynamicContext.setPayPrice(payPrice);




        return router(requestParameter, dynamicContext);
    }



    // ===== 步骤 C：get —— 决定下一个节点 =====
    @Override
    public StrategyHandler<MarketProductEntity, DefaultActivityStrategyFactory.DynamicContext, TrialBalanceEntity> get(MarketProductEntity requestParameter, DefaultActivityStrategyFactory.DynamicContext dynamicContext) throws Exception {
        if(null ==dynamicContext.getGroupBuyActivityDiscountVO() ||
                null ==dynamicContext.getDeductionPrice()||
                null ==dynamicContext.getSkuVO()
        ){
            return errorNode;
        }



        return tagNode;
    }

}
