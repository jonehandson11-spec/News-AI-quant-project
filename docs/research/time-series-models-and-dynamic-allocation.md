# Deep Learning for Financial Time Series Forecasting
## 从时间序列预测基础到 TimesFM、TimeXer 与动态模型权重

**技术研究报告 | 2026年12月**

本文旨在帮助读者从数学原理理解现代时间序列预测架构，尤其是 Google TimesFM、清华大学 THUML 的 Time-Series-Library，以及 Dynamic Model Weighting。所有金融数字均为教学示例，不代表实际回测结果。本文不涉及项目部署、模型训练或生产修改。

---

# Part I. Foundations — 时间序列与预测的数学基础

## 1. 什么是时间序列？

时间序列（Time Series）指按时间顺序排列的一组数值：

$$
x_1,x_2,\ldots,x_t
$$

例如，某一原油合约五个交易日的价格为：

| Trading day | Price |
|---|---:|
| 1 | \$80.00 |
| 2 | \$80.80 |
| 3 | \$80.00 |
| 4 | \$81.20 |
| 5 | \$81.60 |

我们的目标是在第5天某个确定的预测时点，利用当时已经获得的信息预测未来价格或收益。

用数学语言表示：

$$
\hat y_{t+h}=f_\theta(\mathcal I_t)
$$

其中：

- $t$：预测起点（Forecast Origin）。
- $h$：预测跨度（Forecast Horizon）。
- $\mathcal I_t$：在预测时点已经真实可用的信息集合。
- $f_\theta$：预测模型。
- $\theta$：模型需要学习或已经预训练好的参数。
- $\hat y$：模型预测值，区别于实际观测值 $y$。

这里最重要的不是模型有多少参数，而是：

> 模型在预测未来时，是否只使用了当时能够知道的信息？

这也是金融时间序列与普通静态数据分析的重要区别之一。

---

## 2. 为什么应当区分价格与收益率？

金融资产价格通常具有高度自相关。今天的油价接近昨天的油价，即使完全没有预测能力，直接把昨天的价格当作今天的预测，也可能产生很高的价格水平相关性。

因此，更有意义的预测目标通常是收益率（Return）：

$$
R_{t,h}=100\left(\frac{P_{t+h}}{P_t}-1\right)
$$

例如：

$$
P_t=80,\qquad P_{t+1}=81.2
$$

则：

$$
R_{t,1}=100\left(\frac{81.2}{80}-1\right)=1.5\%
$$

另一种常见定义是对数收益率（Log Return）：

$$
r_{t,h}=\ln\frac{P_{t+h}}{P_t}
$$

对数收益的优势是多个时间段的收益可以加总：

$$
\ln\frac{P_2}{P_0}
=
\ln\frac{P_1}{P_0}
+
\ln\frac{P_2}{P_1}
$$

但如果价格可能小于或等于零，例如历史上某些原油期货合约的极端情况，则不能直接使用对数收益，也需要慎重定义普通百分比收益的适用范围。所有模型应统一合约与收益定义，不可临时改变。

---

## 3. 将预测拆成方向、幅度和实际收益

一项收益可以拆解成：

$$
R=D\times M
$$

其中：

$$
D=\operatorname{sign}(R),\qquad M=|R|
$$

| Actual return | Direction | Magnitude |
|---:|---|---:|
| +2.5% | Up | 2.5% |
| −0.4% | Down | 0.4% |
| 0% | Flat | 0% |

这是三个不同的预测问题。

### 3.1 Direction Forecasting

预测未来上涨的概率：

$$
p_t=P(R>0\mid\mathcal I_t)
$$

例如，模型认为 Brent 明日上涨概率为65%。

这并不意味着 Brent 将上涨65%，也不意味着明日一定上涨。

概率模型可以通过 Brier Score 进行评价：

$$
BS=(p-y)^2
$$

其中，实际上涨时 $y=1$，否则 $y=0$。

假设 $p=0.65$：

- 如果实际上涨，损失为 $(0.65-1)^2=0.1225$。
- 如果实际未上涨，损失为 $(0.65-0)^2=0.4225$。

越接近真实概率，长期 Brier Score 越低。方向命中率则反映离散分类结果，两者并不相同。

### 3.2 Magnitude Forecasting

预测未来实际变动的绝对幅度：

$$
\hat M_t=f_M(\mathcal I_t)
$$

评价方法：

$$
MAE_M=\frac1N\sum_{t=1}^{N}\left||R_t|-\hat M_t\right|
$$

例如，模型预测油价变动幅度1.3%，实际下跌1.8%，幅度预测误差是0.5个百分点。它可以正确预测波动幅度，却完全预测错方向。

注意：**绝对收益率和波动率不是同一个概念。**

一小时内价格：

$$
80\to84\to80
$$

最终净变动为0，但期间波动非常大。

因此，标准差、区间高低价差以及未来结束时的绝对收益，是不同预测目标。

### 3.3 Signed Return Forecasting

直接预测有符号收益率：

$$
\hat R_t=f_R(\mathcal I_t)
$$

评价：

$$
MAE_R=\frac1N\sum_{t=1}^{N}|R_t-\hat R_t|
$$

如果用概率和幅度构建一个完整的收益期望，正确的分解不是简单相乘，而是使用条件期望。

设：

$$
p_+=P(R>0),\quad p_-=P(R<0)
$$

$$
\mu_+=E(|R|\mid R>0),\quad
\mu_-=E(|R|\mid R<0)
$$

则：

$$
E(R)=p_+\mu_+-p_-\mu_-
$$

例如：

- 上涨概率60%。
- 上涨条件下平均变动1.5%。
- 下跌概率40%。
- 下跌条件下平均变动2%。

那么：

$$
E(R)=0.6(1.5)-0.4(2)=0.1\%
$$

尽管上涨概率明显超过50%，预期收益仍十分微弱。

这个例子说明：方向和幅度可以分开建模；但从概率分布角度看，两者也不应被假定为必然独立。如果上涨幅度与下跌幅度的分布不同，就必须考虑条件幅度。

---

# Part II. Machine Learning — 模型如何学习？

## 4. 从线性回归开始

最简单的模型为：

$$
\hat y=wx+b
$$

例如，假设某项新闻冲击分数为 $x=2$，模型尝试预测原油收益：

$$
\hat y=0.3x-0.1
$$

得到：

$$
\hat y=0.5\%
$$

此时，0.3是模型对冲击分数的敏感度，-0.1是截距。

更一般地：

$$
\hat y=w_1x_1+w_2x_2+\cdots+w_nx_n+b
$$

或：

$$
\hat y=\mathbf w^\top\mathbf x+b
$$

对于 Brent，可以令输入包括：

| Feature | 含义 |
|---|---|
| $x_1$ | 前一交易日收益 |
| $x_2$ | 历史波动 |
| $x_3$ | 原油库存变化 |
| $x_4$ | 利率或美元变化 |
| $x_5$ | 截止时点可得的供给相关事件分数 |

每个输入有对应参数。但参数的大小不能直接理解为经济因果关系，特别是当各变量量纲不同、彼此高度相关时。

---

## 5. Loss Function 与 Gradient Descent

### 5.1 损失函数

模型需要知道自己错了多少。均方误差（Mean Squared Error）：

$$
L(w,b)=\frac1N\sum_{i=1}^{N}(y_i-\hat y_i)^2
$$

使用平方可以避免正负误差互相抵消，同时更大幅度惩罚极端预测错误。

在实际价格预测中，MSE和MAE都很常见。但两者优化的是不同的统计量：在条件期望存在时，最小化理论期望平方误差对应条件均值；最小化期望绝对误差对应条件中位数。

### 5.2 导数代表什么？

取一个简单的数据样本：

$$
x=2,\quad y=3
$$

模型没有截距：

$$
\hat y=wx
$$

定义：

$$
L(w)=(wx-y)^2
$$

求导：

第一步：

$$
\frac{dL}{dw}
=
2(wx-y)\frac{d(wx-y)}{dw}
$$

第二步：

$$
\frac{d(wx-y)}{dw}=x
$$

于是：

$$
\frac{dL}{dw}=2(wx-y)x
$$

这就是链式法则（Chain Rule）。

假设初始 $w=1$，预测为2，实际为3：

$$
\frac{dL}{dw}=2(2-3)\times2=-4
$$

负梯度代表增加 $w$ 可以在当前位置降低损失。

### 5.3 梯度下降

梯度下降用以下规则更新参数：

$$
w_{\mathrm{new}}
=w_{\mathrm{old}}-\eta\frac{dL}{dw}
$$

其中 $\eta$ 是学习率（Learning Rate）。

令 $\eta=0.1$：

$$
w_{\mathrm{new}}=1-0.1(-4)=1.4
$$

新的预测：

$$
\hat y=1.4\times2=2.8
$$

初始损失：

$$
(2-3)^2=1
$$

新损失：

$$
(2.8-3)^2=0.04
$$

梯度下降的目标，是反复沿着降低损失的方向更新参数。

学习率过大可能导致振荡甚至不收敛；过小则训练进展缓慢。

### 5.4 反向传播（Backpropagation）

一个两层神经网络可以表示为：

$$
z=W_1x+b_1
$$

$$
h=\phi(z)
$$

$$
\hat y=W_2h+b_2
$$

$\phi$ 是激活函数（Activation Function），例如 ReLU 或 GELU。

反向传播运用链式法则，将输出层的误差逐层传回：

$$
\frac{\partial L}{\partial W_1}
=
\frac{\partial L}{\partial\hat y}
\frac{\partial\hat y}{\partial h}
\frac{\partial h}{\partial z}
\frac{\partial z}{\partial W_1}
$$

第一层参数即使没有直接连接到实际目标，也可以通过这条链获得更新方向。

这就是理解 Transformer、动态门控和多任务梯度权重的核心数学基础。

---

## 6. Tensor — 为什么深度学习需要张量？

Tensor 是多维数值数组：

| 维度 | 数学对象 | 示例 |
|---|---|---|
| 0 | Scalar | 一个价格 |
| 1 | Vector | 过去32个价格 |
| 2 | Matrix | 32个时间点×5个指标 |
| 3 | Tensor | 多个训练样本×时间点×指标 |

对于连续时间序列输入，常用：

$$
X\in \mathbb R^{B\times T\times C}
$$

- $B$：Batch Size，批量样本数。
- $T$：Context Length，历史观察长度。
- $C$：Channels 或 Variates，变量数。

例如：

$$
X.shape=(16,128,5)
$$

意味着同时处理16个预测样本，每个样本128个历史时间点，每个时间点5个指标。

输出可以设计为：

$$
\hat Y\in\mathbb R^{16\times1\times1}
$$

即每个样本输出一个未来时间点的 Brent 预测。

若同时预测三个资产未来24期：

$$
\hat Y\in\mathbb R^{16\times24\times3}
$$

需要理解的是：Tensor 中每个维度对应真实含义，不能随意交换时间维、资产维或样本维。

---

# Part III. Transformer — 如何学习时间与变量之间的关系？

## 7. Self-Attention 的原理

Transformer 的核心机制是 Attention（注意力）。它并不是简单地记住最近的数据，而是根据当前问题，为不同输入信息计算相对权重。

假设时间序列包含三个时间点：

$$
x_1,x_2,x_3
$$

对于当前位置，模型需要判断更早的信息是否值得使用。

输入矩阵 $X$ 通过三个可学习的矩阵转换为：

$$
Q=XW_Q
$$

$$
K=XW_K
$$

$$
V=XW_V
$$

其中：

- $Q$：Query，查询向量。
- $K$：Key，键向量。
- $V$：Value，内容向量。

核心公式：

$$
\operatorname{Attention}(Q,K,V)
=
\operatorname{softmax}\left(
\frac{QK^\top}{\sqrt{d_k}}
\right)V
$$

其数学步骤如下。

### 第一步：计算相关性分数

$$
S=QK^\top
$$

矩阵中的每个元素表示一个 Query 与一个 Key 的匹配程度。

### 第二步：缩放分数

$$
S'=\frac{S}{\sqrt{d_k}}
$$

如果向量维度很高，点积的幅度可能很大。这项缩放有助于缓解 softmax 过度饱和的问题。

### 第三步：Softmax 归一化

$$
a_i=\frac{e^{s_i}}{\sum_j e^{s_j}}
$$

假设某个 Query 对三个历史信息算出的分数为：

$$
s=(2,1,0)
$$

则：

$$
a_1=\frac{e^2}{e^2+e^1+1}\approx0.665
$$

$$
a_2\approx0.245,\qquad a_3\approx0.090
$$

三个权重之和等于1。

### 第四步：加权汇总信息

如果三个 Value 的简化数值为10、20、30，则：

$$
O=0.665(10)+0.245(20)+0.090(30)
$$

$$
O=14.25
$$

模型合并信息时赋予第一个信息较大权重。

这里的注意力权重代表内部信息组合，不等同于金融因子的因果影响，也不等同于最终收益预测中的模型权重。

原始 Transformer 公式参见 [Vaswani et al., Attention Is All You Need, NeurIPS 2017](https://proceedings.neurips.cc/paper/2017/hash/3f5ee243547dee91fbd053c1c4a845aa-Abstract.html)。

---

## 8. Multi-Head Attention 与时间序列

多头注意力（Multi-Head Attention）使用多个不同的 $Q,K,V$ 投影：

$$
head_i=\operatorname{Attention}(Q_i,K_i,V_i)
$$

$$
MHA=\operatorname{Concat}(head_1,\ldots,head_k)W_O
$$

不同的头可以在训练中学习不同的关系。例如，在一个金融应用的直觉解释中：

- 一个头可能捕捉短期趋势。
- 一个头可能捕捉长期波动形态。
- 一个头可能学习资产之间的相关性。

不过，不能在未经检验的情况下给具体注意力头固定赋予上述经济含义。

---

## 9. Patching — 为什么将时间序列分块？

普通 Transformer 如果将每个时间点视作一个 Token，长度 $T$ 的序列需要计算大致 $T^2$ 个注意力匹配关系。

对于1024个时间点：

$$
1024^2=1,048,576
$$

如果每32个连续时间点组成一个 Patch：

$$
N=\frac{1024}{32}=32
$$

注意力匹配数量变成：

$$
32^2=1024
$$

这只是注意力矩阵数量的直观比较，不代表完整模型必然获得同样比例的提速，但它解释了为什么 Patching 有助于长序列预测。

Patch Embedding 可以写作：

$$
e_i=W_p[x_i,x_{i+1},\dots,x_{i+p-1}]+b_p
$$

一个长度为 $p$ 的数值片段被映射成一个 $d$ 维向量。

模型不再单独比较每个瞬间，而是在学习多个时间片段之间的结构。

---

## 10. Encoder 和 Decoder 的区别

原始 Transformer 包含 Encoder 和 Decoder。

### Encoder

负责将已经观察到的信息转换成内部表示：

$$
Z=\operatorname{Encoder}(X)
$$

然后可通过输出头生成预测：

$$
\hat Y=W_oZ+b_o
$$

TimeXer 属于这种 Encoder-only 预测思路。

### Decoder-only

使用单套注意力模块处理已有序列，并从上下文推断未来。

TimesFM 原始模型使用类似语言模型的 Decoder-only 架构：

$$
x_1,\dots,x_t
\longrightarrow
\hat x_{t+1},\dots,\hat x_{t+h}
$$

为防止未来信息泄漏，通常使用因果注意力掩码（Causal Mask），使一个位置只能访问允许的历史信息。

重要区别：Decoder-only 并不意味着每次必须逐个预测单一价格。未来可以按 Patch 输出；TimesFM 3.0 更改了推断方式，使用未来掩码块在单次模型前向中形成预测。

---

# Part IV. Google TimesFM — 预训练时间序列基础模型

## 11. TimesFM 的核心思想

传统预测模型针对某个具体资产训练：

$$
\text{Brent history}\to\text{Train model}\to\text{Forecast Brent}
$$

但 TimesFM 的设计是：

$$
\text{大规模多领域时间序列}
\to\text{Pretraining}
\to\text{Foundation model}
$$

之后：

$$
\text{新的Brent历史}
\to\text{已训练的模型}
\to\text{预测}
$$

不一定需要用 Brent 数据重新训练模型。

这叫 Zero-shot Forecasting（零样本预测）。

它与大型语言模型的思路类似：预训练阶段学习大量数据中的一般模式，部署时利用具体上下文推断新的任务。

但大型基础模型具有通用时间序列预测能力，并不自动意味着能够预测金融市场的超额收益。预测稳定性、趋势、季节性较强的序列，与预测高度随机的金融收益率，是不同难度的问题。

原始论文：[Das et al., A Decoder-only Foundation Model for Time-series Forecasting, ICML 2024](https://proceedings.mlr.press/v235/das24c.html)。

---

## 12. TimesFM 2.5 的架构

截至本报告日期，TimesFM 2.5 是2025年9月发布的200M参数版本，也是适合本地研究和商业化技术路线评估的一个选择，其公开权重使用 Apache 2.0 许可证。

核心结构可概括为：

```text
Historical numerical observations
              ↓
Normalization and input patching
              ↓
Patch embeddings
              ↓
Causal Transformer layers
              ↓
Output projection / quantile heads
              ↓
Point and probabilistic forecasts
```

### 12.1 输入与输出

假设输入128个历史收益率：

$$
X=(r_{t-127},\ldots,r_t)
$$

模型预测未来一个时间点：

$$
\hat r_{t+1}=f_\theta(X)
$$

TimesFM 2.5 的官方原生接口对于批量预测，点预测返回：

$$
(B,H)
$$

分位数预测返回：

$$
(B,H,10)
$$

其中第一项是模型给出的均值预测，其余是10%到90%分位数，合计九个分位数。

一般的配置上限为16,384个上下文相关时间点，但实际同时考虑预测跨度、模型配置及实现限制。连续分位数头支持最长1000个预测时间点。

### 12.2 从归一化理解模型

时间序列可能来自完全不同的数值范围：

| Series | Typical scale |
|---|---:|
| Oil price | 80 |
| Gold price | 2,500 |
| Daily return | 0.01 |
| Electricity demand | 100,000 |

归一化可以减少数值尺度差异。简化形式为：

$$
z_i=\frac{x_i-\mu}{\sigma}
$$

其中：

$$
\mu=\frac1T\sum_i x_i,\qquad
\sigma=\sqrt{\frac1T\sum_i(x_i-\mu)^2}
$$

模型先对标准化后的数据推断：

$$
\hat z=f_\theta(z)
$$

然后逆变换回原始量纲：

$$
\hat x=\mu+\sigma\hat z
$$

具体模型中采用的归一化与掩码处理比这项简化公式更复杂；公式用于说明设计思想。

任何用于预测时的归一化都不能提前使用未来数据的均值或标准差。

### 12.3 训练与推理的区别

预训练可以概念性地理解为：

$$
\theta^*=
\arg\min_\theta
\sum_{i,t}
L(y_{i,t:t+h},f_\theta(x_{i,1:t-1}))
$$

大量不同来源的历史片段提供输入与目标，模型通过损失函数更新参数。

在零样本推理时：

$$
\theta=\theta^*
$$

参数保持固定，只改变输入上下文。

官方仓库也提供 TimesFM 2.5 的 LoRA 微调示例，即学习低秩参数更新，降低相对于全模型训练的可训练参数数量。

但在金融市场小样本条件下，微调更有可能增加过拟合风险。是否采用微调必须与冻结权重进行独立对照。

资料：[TimesFM 官方 GitHub](https://github.com/google-research/timesfm)；[2.5 官方模型卡](https://huggingface.co/google/timesfm-2.5-200m-pytorch)；[LoRA 官方示例](https://github.com/google-research/timesfm/blob/master/timesfm-forecasting/examples/finetuning/README.md)。

---

## 13. Quantile Forecasting — 分位数预测

普通点预测只给一个数：

$$
\hat R=0.5\%
$$

但未来可能上涨3%，也可能下跌4%。

更完整的结果可以表示为：

| Quantile | Forecast return |
|---|---:|
| 10% | −2.0% |
| 20% | −1.3% |
| 50% | +0.2% |
| 80% | +1.4% |
| 90% | +2.1% |

### 13.1 什么是10%分位数？

对预测分布 $F$，分位数：

$$
q_\tau=\inf\{x:F(x)\ge\tau\}
$$

对于连续且严格递增的分布，可以直观写成：

$$
P(R\le q_{0.1})=0.1
$$

如果预测分布可靠，未来收益有约10%的概率低于预测的10%分位数。

因此：

$$
[q_{0.1},q_{0.9}]
$$

构成名义80%预测区间。

它并不是参数估计的置信区间；二者含义不同。

### 13.2 Pinball Loss 推导

第 $\tau$ 分位数的损失：

$$
\rho_\tau(y-q)=
\begin{cases}
\tau(y-q),& y\ge q\\
(1-\tau)(q-y),&y<q
\end{cases}
$$

例如预测90%分位数时 $\tau=0.9$。

实际收益为3%，分位数预测为2%：

$$
\rho_{0.9}=0.9(3-2)=0.9
$$

实际收益为1%，预测分位数为2%：

$$
\rho_{0.9}=0.1(2-1)=0.1
$$

因此预测90%分位数时，预测过低的惩罚比预测过高更重。

在分布连续且导数可交换的条件下，期望损失对 $q$ 的导数为：

$$
\frac{dE[\rho_\tau(Y-q)]}{dq}
=
-\tau P(Y>q)+(1-\tau)P(Y<q)
$$

设：

$$
P(Y<q)=F(q)
$$

得到：

$$
\frac{dE[\rho_\tau]}{dq}
=
-\tau(1-F(q))+(1-\tau)F(q)
$$

整理：

$$
=F(q)-\tau
$$

令导数等于零：

$$
F(q)=\tau
$$

所以期望 Pinball Loss 最低的位置就是对应分位数。

上述是分位数回归的一般数学原理，不表示 TimesFM 所有版本、所有训练阶段都使用完全相同的损失实现。

### 13.3 如何用于方向和幅度？

有符号收益分布与绝对收益分布不同：

$$
q_{0.5}(|R|)\ne |q_{0.5}(R)|
$$

例如：

$$
R\in\{-2,-1,+1,+2\}
$$

有符号收益的中位数可以为0，但绝对收益的中位数为1.5。

因此不能把预测收益中位数取绝对值，当作幅度预测。一个可独立验证的设计是：

- 用有符号收益序列预测未来 $R$ 的分布。
- 另外对绝对收益 $|R|$ 建模。
- 对上涨概率进行独立评价；若通过少量分位数近似概率，需要明确插值及尾部假设，不宣称获得完整或已校准的概率分布。

---

## 14. TimesFM 3.0：原生多变量预测

Google Research 于2026年8月31日发布 TimesFM 3.0。

官方资料披露：

- 330M 参数。
- 在超过一万亿时间点的真实及合成数据上预训练。
- 原生支持多变量预测。
- 支持历史外生变量以及历史与已知未来外生变量。
- 输出10%至90%的九个分位数。
- 采用32时间点输入Patch与64时间点输出Patch。
- 原生本地 PyTorch 实现的历史上下文上限为15,360时间点；实际运行还需考虑变量数、预测跨度和内存。

### 14.1 2.5 和3.0的根本区别

TimesFM 2.5 主要建模单个时间序列，官方 XReg 接口可以通过回归与残差预测结合外部变量。

TimesFM 3.0 则能够直接建模：

$$
X_t=
\begin{bmatrix}
R_{\text{Brent},t}\\
R_{\text{WTI},t}\\
R_{\text{Gold},t}\\
\text{Macro driver}_t\\
\text{News indicator}_t
\end{bmatrix}
$$

其中多个资产可以是预测目标，其余变量可以是外生协变量。

模型的内部注意力可以理解成二维网格：

```text
                       时间 →
Brent          t1    t2    t3    t4
WTI            t1    t2    t3    t4
Gold           t1    t2    t3    t4
News factor    t1    t2    t3    t4
```

- 横向使用时间维注意力学习时间依赖。
- 纵向使用变量维注意力学习不同变量之间的关系。

这种将资产和上下文变量同时表示的方式，比单纯将每个资产独立预测更适合研究多资产联动。

但是，跨变量相关性仍然不是因果关系。

### 14.2 Known Future Covariates

未来协变量必须是预测时点已经可以知道的未来信息。

例如：

- 明天是交易日还是假日：可以预先知道。
- 已公开经济数据发布时间：可以预先知道。
- 明天公布的实际库存变化：不能提前知道。
- 明天才出现的战争、制裁或公司新闻：不能提前知道。

如果模型输入后两类真实未来值，就是典型的前视偏差。

TimesFM 3.0 使用遮盖未来目标及未知协变量的方式推断预测跨度；对于已知未来协变量，允许模型访问相应位置。这个架构上的能力不能替代对输入数据可用时点的检验。

### 14.3 许可证差异

TimesFM 3.0 的公开源代码采用 Apache 2.0，但下载模型权重采用独立的 TimesFM Non-Commercial License v1.0，限制其用于非商业、非生产研究；不能简单将3.0本地权重视为可自由商业部署的开源权重。

官方 BigQuery 服务另适用 Google Cloud 服务条款，可用于其允许的商业和生产用途。

对于面向投资人和未来产品的金融研究，必须在具体用途确定后核对权重与商业化许可。现阶段可以优先研究 Apache 2.0 的2.5版本。

资料：[Google Research 3.0 发布公告](https://research.google/blog/timesfm-3-a-zero-shot-foundation-model-for-multivariate-forecasting/)；[3.0 模型卡](https://huggingface.co/google/timesfm-3.0-pytorch)；[权重许可证](https://huggingface.co/google/timesfm-3.0-pytorch/blob/main/LICENSE)。

---

# Part V. THUML Time-Series-Library — 清华大学时间序列实验框架

## 15. TSLib 与 TimesFM 不是同一种东西

Time-Series-Library（TSLib）是清华大学 THUML 团队构建的时间序列研究和实验代码库。

它提供统一的：

- Data Loading。
- Training。
- Validation。
- Testing。
- Forecasting Models。
- Evaluation Metrics。

其结构可以理解为：

```text
Dataset
   ↓
Data loader
   ↓
Select model: DLinear / TimeXer / iTransformer / others
   ↓
Train and validate
   ↓
Evaluate on frozen test data
```

传统模型通常使用研究者自己的数据训练，而 TimesFM 则已经经过预训练，可以作为零样本模型测试。TSLib 也可以作为比较部分预训练模型的统一实验框架。

截至2026年12月，TSLib 官方仓库采用 MIT 许可证；2026年4月的维护公告说明将不再积极增加新功能，旧基准可能不再充分反映前沿研究差异，但基线实现仍具价值。没有正式 GitHub Release 时应使用明确的源码提交版本进行复现。

官方：[THUML Time-Series-Library](https://github.com/thuml/Time-Series-Library)。

---

## 16. DLinear — 用最简单的方法挑战复杂模型

DLinear（Decomposition Linear）首先将观测分解为趋势项与剩余项。

$$
x_t=T_t+S_t
$$

其中：

- $T_t$：Trend，趋势。
- $S_t$：Residual，去趋势后的剩余部分，不保证是真正的统计季节项。

采用移动平均作为趋势估计。简化示意：

$$
T_t=\frac{x_{t-2}+x_{t-1}+x_t}{3}
$$

则：

$$
S_t=x_t-T_t
$$

例如最近三个价格为：

$$
(80,81,82)
$$

当前趋势估计：

$$
T_t=\frac{80+81+82}{3}=81
$$

剩余项：

$$
S_t=82-81=1
$$

接着分别对趋势项和剩余项预测：

$$
\hat T=W_TT+b_T
$$

$$
\hat S=W_SS+b_S
$$

最终：

$$
\hat x=\hat T+\hat S
$$

### 16.1 为什么 DLinear 具有参考价值？

假设移动平均操作可以写成固定线性矩阵 $A$：

$$
T=Ax
$$

因此：

$$
S=x-Ax=(I-A)x
$$

代入预测式：

$$
\hat y=W_TAx+W_S(I-A)x+b_T+b_S
$$

整理：

$$
\hat y=
[W_TA+W_S(I-A)]x+b
$$

令：

$$
W_{\mathrm{effective}}=W_TA+W_S(I-A)
$$

则：

$$
\hat y=W_{\mathrm{effective}}x+b
$$

由此可见，当分解与两个预测分支都是线性操作时，DLinear 总体仍是线性映射。它通过不同参数化方式引入趋势分解的结构偏好，而不是自动获得比任意线性模型更强的非线性表达能力。

这也是 DLinear 适合小样本研究的重要原因：参数结构简单、训练计算量低、结果相对容易理解。

同时，对已高度去趋势的收益序列而言，趋势分解不一定仍然有效。

论文：[Zeng et al., Are Transformers Effective for Time Series Forecasting?, AAAI 2023](https://arxiv.org/abs/2205.13504)。代码：[TSLib DLinear 实现](https://github.com/thuml/Time-Series-Library/blob/main/models/DLinear.py)。

---

## 17. TimeXer — 将外部信息引入时间序列

TimeXer 的主要问题是：

> 当目标变量本身的历史不足以完成预测时，如何有效利用其他影响变量？

例如，目标为 Brent 收益率：

$$
R_{B,t}
$$

外部信息包括：

$$
Z_t=
\begin{bmatrix}
R_{\text{WTI},t}\\
R_{\text{Gold},t}\\
\text{Inventory surprise}_t\\
\text{Supply pressure}_t\\
\text{Monetary policy signal}_t
\end{bmatrix}
$$

在模型中：

- Brent 收益率是 Endogenous Variable（待预测的内生目标序列）。
- 其他外部数值序列是 Exogenous Variables（外生输入）。

这里的“外生”主要表示架构中的目标及辅助变量角色，不证明这些变量在计量经济学意义上严格外生。

### 17.1 TimeXer 的两种 Embedding

目标序列：

$$
X_{\mathrm{en}}\in\mathbb R^{T}
$$

将其划分成多个Patches：

$$
X_{\mathrm{en}}
\to P_1,P_2,\ldots,P_N
$$

每个Patch映射为：

$$
E_i=W_pP_i+b_p
$$

得到：

$$
P_{\mathrm{en}}\in\mathbb R^{N\times d}
$$

外生数据：

$$
X_{\mathrm{ex}}\in\mathbb R^{C\times T}
$$

对每一个外生变量的整段历史编码成一个 Variate Token：

$$
V_j=W_{\mathrm{ex}}X_{\mathrm{ex},j}+b
$$

得到：

$$
V_{\mathrm{ex}}\in\mathbb R^{C\times d}
$$

这种区别很重要：

- 内生目标使用细粒度时间片段学习自身变化。
- 外生变量使用变量级历史表示提供辅助信息。

### 17.2 Global Token：两个世界之间的桥梁

TimeXer 为目标变量设置一个学习到的 Global Token：

$$
G_{\mathrm{en}}\in\mathbb R^{1\times d}
$$

将它与目标序列的Patch拼接：

$$
H=[P_{\mathrm{en}};G_{\mathrm{en}}]
$$

然后使用内生 Self-Attention：

$$
H'=\operatorname{LayerNorm}
(H+\operatorname{SelfAttention}(H))
$$

Global Token 可以通过目标Patches获取时间序列整体信息。

之后，Global Token 作为 Query，外生变量Token作为 Key 和 Value：

$$
Q=G'W_Q
$$

$$
K=V_{\mathrm{ex}}W_K
$$

$$
V=V_{\mathrm{ex}}W_V
$$

计算跨变量注意力：

$$
G''=
\operatorname{LayerNorm}
\left[
G'+
\operatorname{softmax}
\left(\frac{QK^\top}{\sqrt{d_k}}\right)V
\right]
$$

这使模型能够在当前目标历史基础上吸收各个外部变量的信息。

经过多个层次的Self-Attention、Cross-Attention和Feed-Forward模块后，模型输出目标预测。

```text
Brent Historical Patches
            ↓
Self-Attention ─── Global Token
                         ↑
                  Cross-Attention
                         ↑
   WTI / macro / news / other historical covariates
            ↓
     Forecast Brent return
```

### 17.3 TimeXer 的训练目标

原论文采用平方损失来衡量预测误差：

$$
L=\sum_i\|y_i-\hat y_i\|_2^2
$$

给定真实未来目标：

$$
y_{t+1}
$$

预测：

$$
\hat y_{t+1}
$$

计算误差后反向传播到输入Embedding、注意力层和输出投影，更新模型参数。

原生架构并不是直接输出经过金融市场校准的上涨概率或幅度分布。若需要三个独立预测目标，可以通过额外输出头、分位数损失或单独训练等方式研究；这些属于新的实验设计，不是原模型自动提供的能力。

### 17.4 为什么它适合研究 News-to-Market？

在本领域应用中的一个可能设计，是构造少量有经济解释的外生通道：

| Variable | Example |
|---|---|
| Supply disruption | 经确认的供应减少事件 |
| Refining demand | 炼厂原料需求变化 |
| Inventory | 实际库存相对事先预期变化 |
| Transport | 能源运输成本或通行限制 |
| Macro rates | 利率及美元因素 |
| Coverage | 新闻数据是否真实齐备 |

TimeXer 可以让目标序列的Global Token根据上下文学习这些通道的不同关联。

但它不能自动识别：

1. 新闻是否已被市场提前定价；
2. 新闻分数是否正确；
3. 事件发生在历史、当前还是未来；
4. 事件是否重复；
5. 该外生变量是否拥有真正的额外预测价值。

这些问题需要由新闻结构化、数据标准和独立样本检验解决。

另外，TimeXer 的官方 TSLib 实现中，MS 模式将最后一列作为目标，将其余历史列作为外生变量。其相关预测方法使用历史编码输入；不能将未来真实新闻直接填入，并声称是有效预测。

原文：[Wang et al., TimeXer, NeurIPS 2024](https://arxiv.org/html/2402.19072v4)。官方实现：[TimeXer Repository](https://github.com/thuml/TimeXer)；[TSLib TimeXer 源码](https://github.com/thuml/Time-Series-Library/blob/main/models/TimeXer.py)。

---

## 18. PatchTST、iTransformer 与 TimeFilter

| Model | 主要设计 | 适合研究的问题 |
|---|---|---|
| DLinear | 时间序列分解与线性映射 | 简单强基线 |
| PatchTST | 时间窗口划分Patch、共享参数且通道独立 | 局部时间模式 |
| iTransformer | 以变量为Token做注意力 | 多变量依赖 |
| TimeXer | 目标时间Patch与外生变量Token进行交互 | 外生因素对特定目标的预测价值 |
| TimeFilter | 对输入构造的时空图进行Patch级过滤 | 数据充足后的动态关联筛选 |

PatchTST 可以学习时间片段之间的模式，但其核心通道独立设计不等同于直接学习新闻与目标资产之间的跨变量依赖。

iTransformer 将每个历史变量序列表示成一个Token，重点学习不同变量之间的相关结构。

TimeFilter 则研究如何动态筛选有用的时空关系，允许在不同Patch中选择不同关联。但它具有更复杂的可学习结构，需要更充分的样本和独立验证。

资料：

- [PatchTST, ICLR 2023](https://arxiv.org/abs/2211.14730)
- [iTransformer, ICLR 2024](https://proceedings.iclr.cc/paper_files/paper/2024/hash/2ea18fdc667e0ef2ad82b2b4d65147ad-Abstract-Conference.html)
- [TimeFilter, ICML 2025](https://proceedings.mlr.press/v267/hu25ac.html)

---

# Part VI. Dynamic Allocation — 动态权重与专家组合

## 19. 首先区别五种“权重”

这是理解动态模型的关键。

| Weight | 意义 | 更新对象 |
|---|---|---|
| Neural Network Parameters | 神经网络内部参数 | 模型结构 |
| Factor Weights | 特征在预测函数中的系数 | 收益、利率、新闻等 |
| Attention Weights | 模型内部的信息选择 | Tokens或变量 |
| Expert Weights | 不同预测模块的组合权重 | 价格模型、新闻模型等 |
| Task Loss Weights | 不同训练目标的损失权重 | 方向、幅度、收益预测损失 |

此外，真实投资组合中的资金权重（Portfolio Allocation）还涉及投资风险、相关性、交易成本等另外的问题，不应与预测模型权重混为一谈。

用户此前提到的 Dynamic Gradient Weighting，可能对应其中几种不同数学方法。下面逐一说明。

---

## 20. Fixed Forecast Combination

假设有两个专家模型：

- Expert A：Price-only Model。
- Expert B：Price + News Model。

预测分别为：

$$
\hat y_A=0.2\%,\qquad
\hat y_B=1.2\%
$$

固定组合可以定义为：

$$
\hat y=(1-w)\hat y_A+w\hat y_B
$$

假设 $w=0.3$：

$$
\hat y=0.7(0.2)+0.3(1.2)=0.5\%
$$

如果共有 $K$ 个专家：

$$
\hat y=\sum_{i=1}^{K}w_i\hat y_i
$$

通常要求：

$$
w_i\ge0,\qquad \sum_iw_i=1
$$

这样形成的是凸组合（Convex Combination）。

---

## 21. 如何求最优组合权重？

设两个专家的预测误差：

$$
e_A=y-\hat y_A,\qquad
e_B=y-\hat y_B
$$

组合误差为：

$$
e_C=y-[(1-w)\hat y_A+w\hat y_B]
$$

整理：

$$
e_C=(1-w)e_A+we_B
$$

平方：

$$
e_C^2=(1-w)^2e_A^2+w^2e_B^2+
2w(1-w)e_Ae_B
$$

令：

$$
A=E(e_A^2),\quad B=E(e_B^2),\quad C=E(e_Ae_B)
$$

则：

$$
L(w)=(1-w)^2A+w^2B+2w(1-w)C
$$

求导：

$$
L'(w)=-2(1-w)A+2wB+2(1-2w)C
$$

令 $L'(w)=0$，得到：

$$
w^*=\frac{A-C}{A+B-2C}
$$

前提是分母大于零。若要求非负凸组合，则需将不在 $[0,1]$ 内的最优解投影回该区间。

### 数字示例

假设历史估计：

$$
A=1.0,\quad B=1.5,\quad C=0.5
$$

得到：

$$
w^*=\frac{1-0.5}{1+1.5-1}=0.333
$$

虽然B单独预测误差更大，但其预测误差并不完全等同于A，因此组合仍可能有价值。

这就是组合预测的意义：不同专家的错误结构可能互相抵消。

然而，上述参数依赖历史估计。小样本时 $A,B,C$ 都可能具有很大的估计误差，最终估出的“最优权重”未必真的优于简单固定组合。

资料：[Smith & Wallis, A Simple Explanation of the Forecast Combination Puzzle, 2009](https://wrap.warwick.ac.uk/id/eprint/28157/)；[Clark & McCracken, Combining Forecasts From Nested Models](https://www.federalreserve.gov/econres/feds/combining-forecasts-from-nested-models.htm)。

---

## 22. Residual Learning — 学习现有模型没有解释的部分

假设价格模型预测：

$$
\hat y_P=0.4\%
$$

实际为：

$$
y=1.4\%
$$

则误差：

$$
e=y-\hat y_P=1.0\%
$$

现在不再要求新闻模型预测全部收益，而只负责解释价格模型未能解释的部分：

$$
\hat e=\beta z
$$

其中 $z$ 为新闻冲击变量。

最终预测：

$$
\hat y_C=\hat y_P+\beta z
$$

对于训练样本，最小化：

$$
L(\beta)=\sum_t(e_t-\beta z_t)^2
$$

求导：

$$
\frac{dL}{d\beta}
=-2\sum_tz_t(e_t-\beta z_t)
$$

令其为零：

$$
\sum_tz_te_t
=\beta\sum_tz_t^2
$$

因此：

$$
\beta^*=
\frac{\sum_tz_te_t}{\sum_tz_t^2}
$$

如果希望在小样本下防止参数过大，可以使用 Ridge Regularization：

$$
L(\beta)=
\sum_t(e_t-\beta z_t)^2+\lambda\beta^2
$$

求导后：

$$
\beta^*=
\frac{\sum_tz_te_t}
{\sum_tz_t^2+\lambda}
$$

增加 $\lambda$ 会将参数往零收缩。

若新闻与价格预测剩余误差没有稳定关系，则最合理的 $\beta$ 可能接近0。

这不是新闻模块失败，而是说明在给定目标和预测时点，新闻未提供足够额外预测信息。

资料：[Hoerl & Kennard, Ridge Regression, 1970](https://doi.org/10.1080/00401706.1970.10488634)。

---

## 23. Online Gradient Descent — 每次观测后动态调整权重

固定权重假设不同专家在不同市场环境下具有相对稳定的表现。但现实中，一个模型可能在正常市场有效，另一个可能在重大事件后更有价值。

一种简单动态组合方法是：

$$
w_{t+1}=w_t-\eta\frac{\partial L_t}{\partial w_t}
$$

考虑方向概率组合：

$$
p_t=(1-w_t)p_A+w_tp_B
$$

将其整理为：

$$
p_t=p_A+w_t(p_B-p_A)
$$

选择 Brier Loss：

$$
L_t=(p_t-y_t)^2
$$

使用链式法则：

$$
\frac{\partial L_t}{\partial w_t}
=
\frac{\partial L_t}{\partial p_t}
\frac{\partial p_t}{\partial w_t}
$$

第一项：

$$
\frac{\partial L_t}{\partial p_t}=2(p_t-y_t)
$$

第二项：

$$
\frac{\partial p_t}{\partial w_t}=p_B-p_A
$$

因此：

$$
\boxed{
\frac{\partial L_t}{\partial w_t}
=2(p_t-y_t)(p_B-p_A)
}
$$

权重更新：

$$
w_{t+1}=
\operatorname{clip}_{[0,1]}
\left[
w_t-2\eta(p_t-y_t)(p_B-p_A)
\right]
$$

### 数字模拟

假设：

$$
p_A=0.55,\qquad p_B=0.75
$$

当前权重：

$$
w_t=0.3
$$

组合概率为：

$$
p_t=0.7(0.55)+0.3(0.75)=0.61
$$

假设真实市场上涨，即：

$$
y_t=1
$$

则梯度：

$$
g=2(0.61-1)(0.75-0.55)=-0.156
$$

令学习率：

$$
\eta=0.1
$$

更新：

$$
w_{t+1}=0.3-0.1(-0.156)=0.3156
$$

新闻增强专家的组合权重由30%增加至31.56%。

如果实际没有上涨：

$$
y_t=0
$$

梯度变为：

$$
g=2(0.61)(0.2)=0.244
$$

权重更新为：

$$
w_{t+1}=0.3-0.0244=0.2756
$$

也就是降低表现不佳的专家权重。

这项方法不需要训练新的神经网络，可以作为轻量候选。

必须注意：

- 实际标签到账前禁止更新。
- 学习率应使用训练期选定的规则或预注册值。
- 两个专家必须预测同一个资产、同一个起点和同一个目标。
- 缺失专家预测不意味着零预测。
- 动态权重不能保证带来增量收益。
- 每一次更新和实际数据可用时间应能复现。

来源：[Zinkevich, Online Convex Programming, ICML 2003](https://www.cs.cmu.edu/~maz/publications/ICML03.pdf)。

近年时间序列研究的轻量在线模型组合示例：[Lee et al., Lightweight Online Adaption for Time Series Foundation Model Forecasts, ICML 2025](https://proceedings.mlr.press/v267/lee25ag.html)。

---

## 24. Simplex 和 Softmax — 如何保持权重合法？

三个模型的组合权重可以写作：

$$
\mathbf w=(w_1,w_2,w_3)
$$

允许的权重集合：

$$
\Delta^{K-1}
=
\{\mathbf w:w_i\ge0,\ \sum_iw_i=1\}
$$

称为 Simplex。

例如：

$$
(0.5,0.3,0.2)
$$

是合法权重，但是：

$$
(0.5,0.3,0.6)
$$

不是合法的归一化凸组合。

一种方式是每次梯度更新后投影：

$$
\mathbf w_{t+1}
=
\Pi_\Delta
(\mathbf w_t-\eta\nabla L)
$$

对于多个专家，不能简单分别截断各权重并假设总和仍然为1。

另一种方法是通过Softmax自动得到合法权重：

$$
w_i=\frac{e^{z_i}}{\sum_j e^{z_j}}
$$

其中 $z_i$ 是可以自由更新的 Logit 或 Score。

例如：

$$
z=(1,0.5,-0.5)
$$

则：

$$
w\approx(0.547,0.331,0.122)
$$

所有权重为正且总和为1。

Softmax 的梯度为：

$$
\frac{\partial w_i}{\partial z_j}
=
w_i(\delta_{ij}-w_j)
$$

其中 $\delta_{ij}$ 为 Kronecker Delta，若 $i=j$ 则为1，否则为0。

因此提高一个专家的logit，会通过归一化相应影响其他专家的权重。

---

## 25. Learnable Gating 与 Mixture of Experts

在线梯度更新基于过去表现调整总体权重，而Learnable Gating还可以让权重直接随市场状态变化。

假设状态向量：

$$
s_t=
\begin{bmatrix}
\text{Recent volatility}\\
\text{Market trend}\\
\text{Verified event intensity}\\
\text{Data availability}
\end{bmatrix}
$$

门控网络：

$$
z_t=As_t+b
$$

归一化：

$$
w_t=\operatorname{softmax}(z_t)
$$

最终：

$$
\hat y_t=\sum_iw_{i,t}f_i(x_t)
$$

这种结构称为 Mixture of Experts（MoE，混合专家）。

```text
               Market-state features
                        ↓
                 Gating Network
                        ↓
                  Dynamic weights
              ↙         ↓         ↘
         Price-only  Macro-model  News-model
              ↘         ↓         ↙
                    Forecast
```

例如，某个门控网络输出以下教学示意权重：

| Market state | Price model | Macro model | News model |
|---|---:|---:|---:|
| Calm | 70% | 20% | 10% |
| Macro release period | 45% | 40% | 15% |
| Confirmed supply shock | 40% | 20% | 40% |

这些只是直觉示例。真实权重必须从训练数据学习并在独立样本验证，不能直接把不同市场情景的比例预设为正确答案。

### 25.1 门控网络如何学习？

令：

$$
\hat y=\sum_iw_if_i
$$

其中：

$$
w_i=\operatorname{softmax}(z)_i
$$

以平方误差为例：

$$
L=(\hat y-y)^2
$$

先求输出损失：

$$
\frac{\partial L}{\partial\hat y}=2(\hat y-y)
$$

而：

$$
\frac{\partial\hat y}{\partial z_j}
=
\sum_if_i
\frac{\partial w_i}{\partial z_j}
$$

代入Softmax导数：

$$
=
\sum_if_iw_i(\delta_{ij}-w_j)
$$

展开：

$$
=w_jf_j-w_j\sum_if_iw_i
$$

即：

$$
=w_j(f_j-\hat y)
$$

因此：

$$
\boxed{
\frac{\partial L}{\partial z_j}
=
2(\hat y-y)w_j(f_j-\hat y)
}
$$

这个公式说明：专家不仅要与真实市场结果比较，也要与当前组合预测进行比较。

如果门控网络包含 $z=As+b$，再通过链式法则更新 $A,b$，就可以逐渐学习市场状态与模型权重之间的关系。

### 25.2 为什么小样本 MoE 可能失败？

如果只有少量有效交易日，而试图学习大量状态变量、多个专家和多个隐藏层，网络可能记住历史而非学习普遍规律。

还可能出现 Expert Collapse：门控几乎只选择一个专家，其他专家始终没有足够权重，无法提供实际价值。

因此实践中可以考虑：

- 冻结独立训练的专家；
- 采用非常小的线性或逻辑门控；
- 正则化门控权重；
- 保留传统基线作为回退；
- 在时间顺序测试中独立验证。

MoE 原始设计：[Jacobs et al., Adaptive Mixtures of Local Experts, 1991](https://www.cs.toronto.edu/~hinton/absps/jjnh91.pdf)。

---

## 26. Exponential Weights — 指数权重更新

另一种方法不需要计算神经网络梯度，而是根据各专家已经发生的预测损失调整权重。

令专家 $i$ 当前权重为 $w_{i,t}$，已产生的损失为 $\ell_{i,t}$。

更新：

$$
\tilde w_{i,t+1}
=w_{i,t}e^{-\eta\ell_{i,t}}
$$

再归一化：

$$
w_{i,t+1}
=
\frac{\tilde w_{i,t+1}}
{\sum_j\tilde w_{j,t+1}}
$$

损失越大，指数衰减越明显。

### 数字模拟

两个专家初始权重均为0.5：

$$
w_A=w_B=0.5
$$

某一轮实际损失：

$$
\ell_A=0.2,\qquad \ell_B=0.8
$$

令 $\eta=1$：

$$
\tilde w_A=0.5e^{-0.2}=0.4094
$$

$$
\tilde w_B=0.5e^{-0.8}=0.2247
$$

归一化：

$$
w_A\approx0.646,\quad w_B\approx0.354
$$

表现较好的专家权重上升。

实际应用时，可根据目标使用Brier Loss或预先定义的有界、可比较损失。无界的原始收益误差需要额外谨慎设计尺度和理论适用条件。

指数权重的经典理论是 Prediction with Expert Advice，不保证每个时期都优于最优事后模型，其效果仍取决于专家质量、损失定义和市场变化。

资料：[Cesa-Bianchi & Lugosi, Prediction, Learning, and Games, 2006](https://cesa-bianchi.di.unimi.it/predbook/)。

---

## 27. Dynamic Model Averaging — 动态模型平均

Dynamic Model Averaging（DMA）从概率角度处理不同模型在不同时间的适用性。

设上一轮中模型 $i$ 的后验概率为：

$$
\pi_{i,t-1}
$$

使用遗忘因子 $\alpha$：

$$
\tilde\pi_{i,t}
=
\frac{\pi_{i,t-1}^{\alpha}}
{\sum_j\pi_{j,t-1}^{\alpha}}
$$

当 $\alpha<1$ 时，权重分布会变得平坦一些，使此前表现不佳的模型不至于永久失去作用。

随后观察到实际结果 $y_t$，模型 $i$ 给该结果的预测密度为：

$$
p_i(y_t\mid\mathcal I_{t-1})
$$

按照贝叶斯规则更新：

$$
\pi_{i,t}
=
\frac{
\tilde\pi_{i,t}p_i(y_t\mid\mathcal I_{t-1})
}{
\sum_j\tilde\pi_{j,t}p_j(y_t\mid\mathcal I_{t-1})
}
$$

这相当于根据每个模型对实际观测的解释概率调整权重。

DMA 能够结合时间变化的模型参数和模型选择概率，与简单误差加权存在区别。

对于概率预测，组合的是整个预测分布：

$$
F(y)=\sum_iw_iF_i(y)
$$

一般来说：

$$
q_\tau(F)\ne\sum_iw_iq_\tau(F_i)
$$

也就是说，不能随意把各个专家的分位数加权平均，便声称得到了真正的混合分布分位数。应根据完整分布或事先约定的概率融合方法求解。

资料：[Raftery, Kárný & Ettler, Online Prediction Under Model Uncertainty via Dynamic Model Averaging, 2010](https://pmc.ncbi.nlm.nih.gov/articles/PMC2895940/)。

---

# Part VII. Dynamic Task Weighting — 多任务梯度权重

## 28. GradNorm 并不是动态专家组合

假设我们建立一个共享神经网络：

```text
Shared Feature Encoder
         ↓
   ┌─────┼─────┐
Direction Magnitude Signed Return
   Head     Head       Head
```

三个任务的损失：

$$
L_D,\quad L_M,\quad L_R
$$

总损失：

$$
L_{\mathrm{total}}
=
\lambda_DL_D+\lambda_ML_M+\lambda_RL_R
$$

这里的 $\lambda$ 是**训练任务的损失权重**，不是新闻预测模型的外部组合权重，也不是投资组合中的资产权重。

问题在于三个任务损失的量纲和训练难度不一样。

例如：

- 方向任务损失为0.5。
- 幅度任务损失为2.0。
- 有符号收益任务损失为4.0。

直接将这些损失简单相加时，较大的任务损失及其梯度可能主导共享网络训练。但损失数值大不一定意味着对应任务对业务更重要。

### 28.1 GradNorm 的数学结构

设共享参数为 $W$。

任务 $i$ 的梯度大小：

$$
G_i=\|\nabla_W(\lambda_iL_i)\|_2
$$

平均梯度：

$$
\bar G=\frac1K\sum_iG_i
$$

定义相对损失：

$$
\tilde L_i(t)=\frac{L_i(t)}{L_i(0)}
$$

再计算相对训练速度指标：

$$
r_i(t)=
\frac{\tilde L_i(t)}
{\frac1K\sum_j\tilde L_j(t)}
$$

如果某项任务的损失下降得比其他任务慢，那么 $r_i$ 相对较大。

GradNorm 为它设定目标梯度大小：

$$
G_i^*=\bar G[r_i(t)]^\alpha
$$

其中 $\alpha$ 控制平衡强度。

定义梯度权重调整损失：

$$
L_{\mathrm{grad}}
=
\sum_i|G_i-G_i^*|
$$

通过最小化该损失更新任务权重，并将权重重新归一化。在具体算法中，目标梯度 $G_i^*$ 在计算任务权重梯度时保持为固定目标。

### 28.2 数字示例

两个任务初始损失分别为1和4，经过部分训练后降到0.5和3.2：

$$
\tilde L_1=0.5,\quad \tilde L_2=0.8
$$

平均相对损失：

$$
\frac{0.5+0.8}{2}=0.65
$$

于是：

$$
r_1=0.5/0.65=0.769
$$

$$
r_2=0.8/0.65=1.231
$$

第二个任务学习速度较慢。

假设平均梯度为2，且 $\alpha=1$：

$$
G_1^*=1.538
$$

$$
G_2^*=2.462
$$

GradNorm 尝试让第二个任务从共享网络获得较大的训练梯度，以平衡不同任务的学习进度。

但它不会告诉我们：

- Brent 应当由新闻占30%还是60%的预测权重。
- 方向信号是否真的有效。
- 新闻预测是否能胜过传统价格模型。

它解决的是训练过程中的多任务优化失衡问题。

原始论文：[Chen et al., GradNorm, ICML 2018](https://proceedings.mlr.press/v80/chen18a.html)。

---

## 29. PCGrad、Uncertainty Weighting 与 FAMO

### PCGrad

如果两个任务梯度为 $g_i,g_j$，且：

$$
g_i^\top g_j<0
$$

说明它们在当前参数位置具有相互冲突的方向。

PCGrad 可以把任务 $i$ 的梯度投影到任务 $j$ 梯度的法平面：

$$
g_i'
=
g_i-\frac{g_i^\top g_j}{\|g_j\|^2}g_j
$$

这消除了两者之间相互冲突的投影部分。

例如：

$$
g_i=(1,1),\qquad g_j=(-1,0)
$$

点积：

$$
g_i^\top g_j=-1
$$

因此：

$$
g_i'=(0,1)
$$

新的梯度不再沿与 $g_j$ 直接冲突的方向更新。

论文：[Yu et al., Gradient Surgery for Multi-Task Learning, NeurIPS 2020](https://proceedings.neurips.cc/paper/2020/hash/3fe78a8acf5fda99de95303940a2420c-Abstract.html)。

### Uncertainty Weighting

不确定性加权使用各任务的不确定性参数调整损失的贡献。以高斯回归形式为例：

$$
L_{\mathrm{total}}
=
\sum_i\left[
\frac{1}{2\sigma_i^2}L_i+\log\sigma_i
\right]
$$

这使拥有更大观测不确定性的任务可以获得不同损失权重，同时对无限制增大不确定性参数进行惩罚。

原论文针对不同任务的统计似然采用相应形式，不能将上述高斯回归式机械用于所有分类任务。

论文：[Kendall, Gal & Cipolla, Multi-Task Learning Using Uncertainty to Weigh Losses, CVPR 2018](https://arxiv.org/abs/1705.07115)。

### FAMO

FAMO（Fast Adaptive Multitask Optimization）研究如何更有效率地实现多任务损失平衡，减少需要单独计算、存储所有任务梯度所带来的额外计算量。

它是未来共享神经网络的优化候选，而不是 News-to-Market 的直接价格预测模型。

论文：[Liu et al., FAMO, NeurIPS 2023](https://proceedings.neurips.cc/paper_files/paper/2023/hash/b2fe1ee8d936ac08dd26f2ff58986c8f-Abstract-Conference.html)。[作者 MIT 许可实现](https://github.com/Cranial-XIX/FAMO)。

---

# Part VIII. Evaluation — 如何验证模型确实有效？

## 30. 为什么不能随机划分金融时间序列？

普通机器学习经常对数据随机执行：

- Training 70%。
- Validation 15%。
- Test 15%。

但对于金融时间序列，随机划分会使模型训练时获得较晚的市场状态，而在测试时预测较早的数据。

这与真实预测的信息顺序不同。

应采用按时间划分：

```text
2018 — 2022           2023—2024          2025—2026
     Train      →       Validation      →       Test
```

实际范围应根据真实可用的数据决定。

并且：

- 训练集用于学习参数。
- 验证集用于选择超参数、模型和停止规则。
- 最终测试集只用于检验已经冻结的候选。

### Rolling Window

```text
Train 1 ─────► Test 1
     Train 2 ─────► Test 2
          Train 3 ─────► Test 3
```

滚动训练可以逐步适应市场变化，但每次训练只能使用当时已结算且可得的标签。

### Expanding Window

```text
Train 1 ────► Test 1
Train 1+2 ───────► Test 2
Train 1+2+3 ───────────► Test 3
```

其优点是使用越来越多的信息，缺点是旧市场状态可能与当前市场不同。

两种方法没有必然的优劣，应在冻结的验证规则下选择。

---

## 31. 六种常见的数据泄漏

### 31.1 未来新闻

2026年12月10日才发布的新闻，不能用于预测12月9日的收益。

### 31.2 历史补采误当实时

2026年12月才把某篇2025年文章加入数据库，不意味着原有系统在2025年就收到、解析和评分了它。可进行历史重建研究，但应与真实前向预测分开。

### 31.3 修订后经济数据

当前数据库中的历史通胀值可能已经被修订。研究当时可得信息必须使用相应发布版本（Vintage）。

### 31.4 合约与时间匹配错误

如果用一个原油期货合约的起始价格、另一个合约的结束价格来计算收益，就可能混入合约换月价差。

### 31.5 数据归一化使用未来样本

使用整个数据集计算均值和标准差再进行时间划分，会使训练数据间接包含未来分布信息。

### 31.6 反复调整已测试样本

每次查看测试集之后再优化参数，最终将该测试集变成训练或验证数据的一部分。

须特别注意 TSLib 官方训练流程：其自定义数据加载按顺序进行70%训练、10%验证、20%测试，归一化器在训练数据拟合；但默认长期预测实验代码会在每个epoch计算并打印测试损失。虽早停根据验证损失，研究者仍可能因为看到测试结果而人为调参。

正式时间序列研究应隔离最终测试结果，冻结候选后再运行。

源码：[Dataset Loading](https://github.com/thuml/Time-Series-Library/blob/main/data_provider/data_loader.py)；[Long-term Forecasting Experiments](https://github.com/thuml/Time-Series-Library/blob/main/exp/exp_long_term_forecasting.py)。

---

## 32. 建立同键对照

比较三个模型：

| Model | Input |
|---|---|
| A: Price-only | 过去行情及传统价格特征 |
| B: News-only | 截止时点可得的新闻结构化特征 |
| C: Price + News | 以上两者 |

必须确保：

$$
\mathcal S_A=\mathcal S_B=\mathcal S_C
$$

其中 $\mathcal S$ 表示被评价的样本集合。

这意味着对同一个资产、同一个期货合约、同一个预测起点及目标跨度得到预测。

同时，完整计划中的预测覆盖率必须单独报告。

例如计划预测100次，某模型只在预测较容易的20次输出结果，不能因为它命中15次而直接与完整预测100次的模型比较。

同键有效预测上的质量与全计划覆盖率是两个独立的验收维度。

---

## 33. 相关性与误差检验

如果模型声称新闻提供额外预测价值，可以先检验新闻指标 $X_t$ 与未来收益 $R_{t+1}$ 的相关关系。

Pearson Correlation：

$$
\rho=
\frac{\operatorname{Cov}(X,R)}
{\sigma_X\sigma_R}
$$

它衡量线性关系。

Spearman Correlation 是对变量秩进行Pearson相关，适用于研究单调关系及部分非线性结构。

但相关性不是因果关系，也不是净增量预测价值。

因此还需要比较双方在相同样本上的损失：

$$
d_t=L_{A,t}-L_{C,t}
$$

如果：

$$
\bar d=\frac1N\sum_td_t>0
$$

说明组合模型在这批样本的平均损失更低。

只有在考虑时间自相关、有效样本量和资产间同日相关后，进一步使用合适的配对区块重采样或预先指定的统计方法，才能判断改善是否稳定。

如果置信区间跨过0，应明确说明当前证据无法排除无增量改善的情况。

---

# Part IX. 综合架构与研究路线

## 34. 四种架构解决的不同问题

以下是供学习和设计讨论使用的结构示意，并非已经训练或验证的系统。

### Option A — Traditional Price Baseline

$$
\hat y_P=f_P(\text{past prices, volatility, trend})
$$

价值：建立能够被独立比较的传统基线。

### Option B — Foundation Model Expert

$$
\hat y_F=f_{\text{TimesFM}}(\text{historical returns})
$$

价值：利用基础模型的预训练能力，作为额外价格专家。

### Option C — News Residual Model

$$
\hat y_N=\hat y_P+g(\text{as-of news features})
$$

价值：仅研究新闻对原模型残余误差的解释能力。

### Option D — Exogenous-aware Neural Forecaster

$$
\hat y_X=
f_{\text{TimeXer}}(
\text{target history},
\text{historical covariates}
)
$$

价值：数据充分时学习目标资产与外部变量之间更复杂的交互。

最后可以研究动态专家组合：

$$
\hat y_t=
\sum_{i\in\{P,F,N,X\}}
w_{i,t}\hat y_{i,t}
$$

但专家数量越多，权重模型的估计风险也越大。

---

## 35. 如何理解这四类方法的优先级？

| 方法 | 核心学习目标 | 自有标签需求 | 主要局限 |
|---|---|---:|---|
| Ridge/DLinear | 简洁线性映射 | 相对较低 | 复杂交互能力有限 |
| TimesFM 2.5 | 广泛预训练模式、零样本推断 | 零样本不需重新训练 | 单变量核心、金融适用性需验证 |
| TimeXer | 内生与外生信息融合 | 较高 | 依赖可靠特征与足够独立样本 |
| Dynamic Expert Weighting | 结合多个专家的预测 | 需要真实已结算反馈 | 专家可能同时失效、动态权重过拟合 |
| GradNorm | 平衡多个训练任务 | 需要共享可训练架构 | 不直接提供预测增量 |

从科学研究角度，最重要的问题不是是否使用最先进模型，而是：

> 给定同样的可得信息，复杂模型能否在未见数据上比更简单的模型预测得更好？

在小样本、事件稀疏、市场高噪声的条件下，简单模型具有重要的比较价值。

---

## 36. 建议学习顺序

如果读者目前具有工程数学、概率统计和线性代数基础，我建议按以下顺序掌握：

1. **Linear Regression & Ridge Regression**：理解矩阵、损失函数、正则化。
2. **Gradient Descent & Backpropagation**：掌握参数优化的链式法则。
3. **Probability & Quantile Forecasting**：理解方向、幅度、收益分布的关系。
4. **Tensor & Patch Embedding**：理解数字如何进入神经网络。
5. **Self-Attention & Cross-Attention**：理解Transformer如何使用历史与外部变量。
6. **TimesFM**：理解预训练、零样本与概率预测。
7. **DLinear & TimeXer**：理解传统低维模型与现代外生变量架构的设计取舍。
8. **Dynamic Weighting & MoE**：掌握专家组合、在线梯度与门控模型。
9. **GradNorm & Multi-task Learning**：理解多任务共享网络训练。
10. **Out-of-sample Validation**：最终用严格的时间序列检验决定哪些方法值得实际应用。

---

# Conclusion

TimesFM 代表广泛预训练后直接预测的 Time Series Foundation Model 路线；TSLib 则提供包括 DLinear、TimeXer 等在内的统一实验框架。

DLinear 提醒我们不要低估简单模型。TimeXer 说明预测目标自身的历史之外，可以进一步学习外部信息与目标之间的复杂关系。TimesFM 提供不必从零训练的预测能力。动态梯度与 MoE 则可以用于在多个真实有效的专家之间进行组合。

GradNorm 解决另一个问题：当多个预测任务共享神经网络时，如何平衡训练梯度。它不等于给新闻、价格和宏观因素动态分配最终预测权重。

这些方法并不互相排斥，但**模型的复杂度应当服从于证据，而不是用复杂度代替证据**。完整的研究需要同时验证方向、幅度、有符号收益率以及数据覆盖与概率校准，并且明确区分历史回放、样本外结果和真实前向预测。

本文所有案例均为原理说明及候选设计，未运行任何项目训练，没有宣称这些方案已经改善实际油价预测。
