module hybrid_multiplier_4bit (
    input  [3:0] a,
    input  [3:0] b,
    output [7:0] product
);

    wire [3:0] p0;
    wire [3:0] p1;
    wire [3:0] p2;
    wire [3:0] p3;

    assign p0 = a & {4{b[0]}};
    assign p1 = a & {4{b[1]}};
    assign p2 = a & {4{b[2]}};
    assign p3 = a & {4{b[3]}};

    /*
     * For this verification stage we form the
     * partial-product rows explicitly.
     */

    wire [7:0] pp0;
    wire [7:0] pp1;
    wire [7:0] pp2;
    wire [7:0] pp3;

    assign pp0 = {4'b0,p0};
    assign pp1 = {3'b0,p1,1'b0};
    assign pp2 = {2'b0,p2,2'b0};
    assign pp3 = {1'b0,p3,3'b0};

    /*
     * Exact reference summation.
     * This is used only to verify the partial-product
     * generation before implementing the compressor tree.
     */

    assign product = pp0 + pp1 + pp2 + pp3;

endmodule