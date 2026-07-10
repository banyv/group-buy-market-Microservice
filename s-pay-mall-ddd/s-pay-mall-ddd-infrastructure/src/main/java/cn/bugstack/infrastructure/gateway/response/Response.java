package cn.bugstack.infrastructure.gateway.response;


// 代码导读：这个网关类负责调用外部 HTTP/RPC 服务，把远程接口细节封装在基础设施层。
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.io.Serializable;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class Response<T> implements Serializable {

    private static final long serialVersionUID = 7000723935764546321L;

    private String code;
    private String info;
    private T data;

}
