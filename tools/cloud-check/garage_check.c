/* Short-lived MH2p diagnostics. No raw replies, addresses or identifiers are printed. */
#ifdef __QNXNTO__
#include "aeabi_shim.h"
#endif
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <signal.h>
#include <time.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <netdb.h>
#include <ifaddrs.h>
#include <net/if.h>

static const char *const names[] = {"ecm0", "bcm0", "bcm1", "bcm2", "mlan0"};
#define COUNT(a) (sizeof(a)/sizeof((a)[0]))

static void interfaces(const struct in_addr *source) {
    struct ifaddrs *list = NULL;
    if (getifaddrs(&list)) { puts("网络接口信息不可用"); return; }
    const char *route = "其他或未知";
    for (size_t i=0; i<COUNT(names); ++i) {
        int found=0, ready=0;
        for (struct ifaddrs *p=list; p; p=p->ifa_next) {
            if (!p->ifa_name || strcmp(names[i], p->ifa_name)) continue;
            found=1;
            if (!p->ifa_addr || p->ifa_addr->sa_family!=AF_INET) continue;
            struct in_addr ip=((struct sockaddr_in *)p->ifa_addr)->sin_addr;
            if ((p->ifa_flags & IFF_UP) && ip.s_addr) ready=1;
            if (source && source->s_addr==ip.s_addr) route=names[i];
        }
        if (!source) printf("  %s：%s\n",names[i], ready?"已启用且有 IPv4":found?"存在，未就绪":"未见");
    }
    if (source) printf("  连接使用的本机接口：%s\n",route);
    freeifaddrs(list);
}

static int dial(struct in_addr addr, unsigned short port) {
    struct sockaddr_in sa;
    memset(&sa,0,sizeof sa);
#ifdef __QNXNTO__
    sa.sin_len=sizeof sa;
#endif
    sa.sin_family=AF_INET;
    sa.sin_addr=addr;
    sa.sin_port=htons(port);
    int fd=socket(AF_INET,SOCK_STREAM,0);
    if (fd<0) return -1;
    if (connect(fd,(struct sockaddr *)&sa,sizeof sa)) { close(fd); return -1; }
    return fd;
}

static void online(void) {
    puts("公共连通性测试：开始域名解析");
    struct addrinfo hints, *res=NULL;
    memset(&hints,0,sizeof hints);
    hints.ai_family=AF_INET;
    hints.ai_socktype=SOCK_STREAM;
    if (getaddrinfo("www.baidu.com",NULL,&hints,&res) || !res) {
        puts("  IPv4 域名解析失败，未连接。"); return;
    }
    struct in_addr addr=((struct sockaddr_in *)res->ai_addr)->sin_addr;
    freeaddrinfo(res);
    unsigned long a=ntohl(addr.s_addr);
    if ((a>>24)==0 || (a>>24)==10 || (a>>24)==127 || (a>>16)==0xa9fe ||
        (a>>20)==0xac1 || (a>>16)==0xc0a8 || (a>>22)==0x191 || (a>>24)>=224) {
        puts("  解析到非公共地址，跳过连接。"); return;
    }
    puts("  域名解析成功，尝试 TCP 443");
    int fd=dial(addr,443);
    if (fd<0) { puts("  TCP 443 未连通。"); return; }
    puts("  TCP 443 已建立连接；未验证 HTTPS、证书或私有云域名。");
    struct sockaddr_in local;
    socklen_t len=sizeof local;
    if (!getsockname(fd,(struct sockaddr *)&local,&len)) interfaces(&local.sin_addr);
    close(fd);
}

/* Select exact literals from the compact Java formatFullSnapshotJson response only. */
static int boolean(const char *s,const char *key) {
    const char *p=strstr(s,key);
    if (!p) return -1;
    p+=strlen(key);
    if (!strncmp(p,"true",4) && (p[4]==','||p[4]=='}')) return 1;
    if (!strncmp(p,"false",5) && (p[5]==','||p[5]=='}')) return 0;
    return -1;
}
static const char *availability(int value) { return value==1?"有有效数据":"未知"; }

static void summarize(const char *s) {
    int dash=boolean(s,"\"dashValid\":");
    int air=boolean(s,"\"airOpeningsKnown\":");
    int trunk=boolean(s,"\"trunkKnown\":");
    if (dash<0 && air<0 && trunk<0) { puts("  未识别车况格式"); return; }
    printf("  仪表遥测：%s\n",availability(dash));
    const char *fuel=strstr(s,"\"fuelPct\":");
    int pct=-1;
    if (fuel && dash==1) {
        fuel+=strlen("\"fuelPct\":");
        char *end=NULL;
        long n=strtol(fuel,&end,10);
        if (end!=fuel && (*end==','||*end=='}') && n>=0 && n<=100) pct=(int)n;
    }
    printf("  油量：%s\n",availability(pct>=0));
    const char *keys[]={"\"doorsOpen\":","\"windowsOpen\":","\"roofOpen\":","\"trunkOpen\":"};
    const char *labels[]={"车门组","车窗组","天窗","后备箱"};
    for (size_t i=0;i<COUNT(keys);++i)
        printf("  %s：%s\n",labels[i],availability((i==3?trunk:air)==1 && boolean(s,keys[i])>=0));
    int lock=boolean(s,"\"locked\":")>=0 || boolean(s,"\"doorsLocked\":")>=0 ||
             boolean(s,"\"centralLocked\":")>=0;
    puts(lock?"  门锁：发现候选布尔字段，语义与时效待验证。":"  门锁：未见支持的独立锁车字段。");
}

static void snapshot(void) {
    if (access("/mnt/app/eso/hmi/lsd/jars/VWVoiceClimate.jar",F_OK)) {
        puts("车况插件：默认路径未找到，跳过本机快照。"); return;
    }
    puts("车况插件：文件存在，尝试只读快照");
    struct in_addr addr;
    addr.s_addr=htonl(INADDR_LOOPBACK);
    int fd=dial(addr,6001);
    if (fd<0) { puts("  快照服务未就绪"); return; }
    const char req[]="GET /snapshot HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n";
    static char buf[65536];
    size_t used=0;
    if (send(fd,req,sizeof req-1,0)==(ssize_t)(sizeof req-1)) {
        while (used<sizeof buf-1) {
            ssize_t n=recv(fd,buf+used,sizeof buf-1-used,0);
            if (n<=0) break;
            used+=(size_t)n;
        }
    }
    close(fd);
    buf[used]=0;
    char *body=strstr(buf,"\r\n\r\n");
    if (!body || (strncmp(buf,"HTTP/1.1 200 ",13) && strncmp(buf,"HTTP/1.0 200 ",13))) {
        puts("  无有效响应或需要认证，未读取凭据。"); return;
    }
    body+=4;
    if (*body!='{' || used==sizeof buf-1 || buf[used-1]!='}') {
        puts("  响应格式不匹配或不完整。"); return;
    }
    summarize(body);
}

int main(int argc,char **argv) {
    if (argc!=2) return 2;
    setvbuf(stdout,NULL,_IONBF,0);
    signal(SIGPIPE,SIG_IGN);
    signal(SIGALRM,SIG_DFL);
    alarm(8);
    struct timespec t;
    if (!clock_gettime(CLOCK_MONOTONIC,&t)) printf("  单调时钟：%ld 秒\n",(long)t.tv_sec);
    if (!strcmp(argv[1],"local") || !strcmp(argv[1],"clock")) {
        struct stat st;
        if (!stat("/tmp/dash.state",&st) && S_ISREG(st.st_mode) && st.st_mtime>0)
            printf("  仪表缓存修改时间（Unix 秒）：%ld\n",(long)st.st_mtime);
        else puts("  仪表缓存时间不可用");
    }
    if (!strcmp(argv[1],"online")) online();
    else if (!strcmp(argv[1],"local")) { interfaces(NULL); snapshot(); }
    else if (strcmp(argv[1],"clock")) return 2;
    return 0;
}
