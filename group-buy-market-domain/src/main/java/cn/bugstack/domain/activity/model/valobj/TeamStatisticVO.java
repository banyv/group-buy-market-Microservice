package cn.bugstack.domain.activity.model.valobj;



// 代码导读：这个值对象用于表达状态、类型或不可拆分的业务值，让代码少用魔法字符串和裸数字。
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;

@Getter
@Builder
@AllArgsConstructor
@NoArgsConstructor
public class TeamStatisticVO {

    private Integer allTeamCount;

    private Integer allTeamCompleteCount;

    private Integer allTeamUserCount;

}
