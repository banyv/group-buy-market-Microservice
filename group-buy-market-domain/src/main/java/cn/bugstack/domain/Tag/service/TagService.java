package cn.bugstack.domain.Tag.service;



// 代码导读：这个服务负责人群标签任务，把用户标签明细写入 Redis BitSet 供营销试算快速判断。
import cn.bugstack.domain.Tag.adapter.repository.ITagRepository;
import cn.bugstack.domain.Tag.model.entity.CrowdTagsJobEntity;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import javax.annotation.Resource;
import java.util.ArrayList;
import java.util.List;

@Slf4j
@Service
public class TagService implements ITagService {

    @Resource
    private ITagRepository  repository;


    @Override
    public void execTagBatchJob(String tagId, String batchId) {

       CrowdTagsJobEntity crowdTagsJobEntity =  repository.queryCrowdTagsJobEntity(tagId,batchId);

       //采集用户数据
       List<String> userIdList = new ArrayList<String>(){{
           add("wangqin");
           add("niuzi");
       }};

       for(String userId : userIdList){
           repository.addCrowdTagUserId(tagId,userId);
       }


       //更新人群标签统计量
        repository.updateCrowdTagsStatistics(tagId,userIdList.size());




    }
}
